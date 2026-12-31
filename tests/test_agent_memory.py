import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent_memory import Memory
from strategy_builder import tokens

OPTIONS = dict(model='fake')


class MemoryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/'memory.db'
        self.m = Memory(self.path, 'chat', embedding_base_url='')
        self.addCleanup(self.m.db.close)
        self.calls = []
        self.fail = None
        self.links = []
        mock = patch('agent_memory.llm.request', side_effect=self.reply)
        mock.start()
        self.addCleanup(mock.stop)

    def reply(self, opts, path, body):
        self.assertFalse(self.m.db.in_transaction)
        payload = json.loads(body['messages'][1]['content'])
        self.calls.append(payload)
        if 'new_facts' in payload:
            if self.fail == 'links':
                raise ValueError('offline')
            result = self.links
        else:
            text = payload['new_turn']['user']
            if text == self.fail:
                raise ValueError('offline')
            s, r, o = text.split(' ', 2)
            if 'existing_nodes' in payload:
                result = [s]
            else:
                result = [dict(subject=s, relation=r, object=o, quote=text),
                          dict(subject=s, relation=r, object='invented', quote=text),
                          dict(subject=s, relation=r, object=o, quote='fake')]
        return dict(choices=[dict(message=dict(content=json.dumps(result)))])

    def build(self, *messages, **kwargs):
        for msg in messages:
            self.m.add_turn(msg, 'ok')
        stats = self.m.build(OPTIONS, **kwargs)
        self.assertEqual(stats['failed'], [])
        return stats

    def test_resume_and_append(self):
        self.fail = 'fee cost ten'
        self.m.add_turn(self.fail, 'ok')
        self.m.add_turn('fee cost twenty', 'ok')
        stats = self.m.build(OPTIONS)
        self.assertEqual(stats['failed'], [dict(turn=1, step='facts', error='offline')])
        self.assertEqual(stats['facts'], 1)
        self.assertEqual(len(self.calls), 5)
        self.m.db.close()
        self.m = Memory(self.path, 'chat', embedding_base_url='')
        self.addCleanup(self.m.db.close)
        self.calls.clear()
        self.fail = None
        self.assertEqual(self.build()['facts'], 2)
        self.assertEqual(len(self.calls), 3)
        self.assertIn('1.1', self.calls[-1]['earlier_facts'])
        self.calls.clear()
        self.build()
        self.assertFalse(self.calls)
        self.build('fee cost thirty')
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.calls[0]['existing_nodes'], ['fee'])
        with Memory(self.path, 'other') as other:
            self.assertEqual(other.stats()['turns'], 0)

    def test_retry_relations_only(self):
        self.fail = 'links'
        self.m.add_turn('Atlas cost ten', 'ok')
        self.m.add_turn('Atlas cost twenty', 'ok')
        self.assertEqual(self.m.build(OPTIONS)['failed'][0]['step'], 'relations')
        self.fail = None
        self.calls.clear()
        self.build()
        self.assertEqual(len(self.calls), 1)
        self.assertIn('new_facts', self.calls[0])
        self.assertEqual(self.m.graph()['facts'][0]['superseded_by'], 2)

    def test_node_limit(self):
        self.build('Early is secret', *(f'N{i} is value' for i in range(42)), 'Goal includes secret')
        shown = [p['existing_nodes'] for p in self.calls if 'existing_nodes' in p][-1]
        self.assertEqual(len(shown), 40)
        self.assertTrue({'Early', 'N41', 'N40'} <= set(shown))

    def test_linked_passage(self):
        self.links = [{'from': '2.1', 'to': '1.1', 'type': 'because'}]
        self.build('Transit status delayed', 'Transit cost fifteen')
        self.m.add_turn('padding '*300, 'ok')
        text, info = self.m.context('fifteen', 120, recent=0, facts=1)
        self.assertIn('Transit status delayed', text)
        self.assertEqual(len(info['passages']), 2)

    def test_depth_and_causality(self):
        self.build('Cedar located_at Rome', 'Birch includes Cedar', 'Oak requires Birch',
                   'Oak cost seven', 'Oak cost nine', depth=0)
        original = self.m._facts(5)
        for depth in range(3):
            if depth:
                self.calls.clear()
                self.assertFalse(self.m.relate(OPTIONS, depth=depth)['failed'])
            query = next(p for p in self.calls if '4.1' in p.get('new_facts', {}))
            self.assertEqual(set(query['earlier_facts']), set(['3.1', '2.1', '1.1'][:depth+1]))
            self.assertEqual(original, self.m._facts(5))

    def test_vectors(self):
        seen = []
        def embed(batch):
            self.assertFalse(self.m.db.in_transaction)
            seen.extend(batch)
            return [[1, 0] if 'Cedar' in x or 'Oak' in x else [0, 1] for x in batch]
        self.m.embed = embed
        self.m.model = 'test'
        self.build('Cedar located_at Rome', 'Oak cost seven', node_search='vector')
        self.assertIn('1.1', self.calls[-1]['earlier_facts'])
        self.assertTrue(any(s.startswith('task:') for s in seen))
        self.m.relate(OPTIONS, node_search='both')
        self.assertEqual(len(seen), len(set(seen)))

    def test_links_and_replacements(self):
        self.links = [{'from': '2.1', 'to': '1.1', 'type': 'replaces'},
                      {'from': '2.1', 'to': '2.1', 'type': 'because'},
                      {'from': '1.1', 'to': '2.1', 'type': 'related'},
                      {'from': '4.1', 'to': '3.1', 'type': 'replaces'}]
        stats = self.build('Atlas requires red', 'Atlas prefers blue', 'gate is open', 'gate is closed')
        self.assertEqual(stats['links'], 1)
        fs = self.m.graph()['facts']
        self.assertNotIn('superseded_by', fs[0])
        self.assertEqual(fs[2]['superseded_by'], 4)
        self.m.add_turn('padding '*300, 'ok')
        text, info = self.m.context('gate open', 100, recent=0, facts=8)
        self.assertIn('(until t4, then: closed)', text)
        self.assertIn('3.1', info['facts'])
        self.assertIn('gate is open', text)

    def test_user_first(self):
        self.m.add_turn('I spend money', 'spend')
        self.m.add_turn('padding '*80, 'ok')
        for question, active in [('How much did I spend?', True), ('yourself-free spend', True),
                                 ('What did you recommend?', False), ('our previous conversation', False)]:
            _, info = self.m.context(question, 12, recent=0)
            self.assertEqual(info['user_first'], active)
            if active:
                self.assertEqual(info['passages'], [1])
        _, info = self.m.context('spend', 12, recent=0, user_first=False)
        self.assertEqual(info['passages'], [2])
        self.assertFalse(self.m.context('spend', 999)[1]['user_first'])
        for value in ('on', 1, None):
            with self.assertRaises(ValueError):
                self.m.context('spend', 999, user_first=value)
        output = subprocess.check_output([sys.executable, 'agent_memory.py', 'context', '--db', str(self.path),
                                          '--conversation', 'chat', '--question', 'spend', '--recent', '0',
                                          '--budget', '12', '--user-first', 'off'])
        self.assertEqual(json.loads(output)['breakdown']['passages'], [2])

    def test_passage_order_and_cost(self):
        self.m.add_turn('train to 서울', 'train')
        self.m.add_turn('train train', 'late train')
        self.m.add_turn('padding '*80, 'ok')
        for budget in range(60):
            text, info = self.m.context('train', budget, recent=0, user_first=False)
            self.assertLessEqual(tokens(text), budget)
            self.assertEqual(tokens(text), sum(info['layers'].values()))
        self.assertEqual(info['passages'], [1, 2, 3, 4])
        self.assertLess(text.index('train to 서울'), text.index('train train'))

    def test_equal_search_weights(self):
        self.m.add_turn('train', 'train ticket')
        self.m.add_turn('padding '*80, 'ok')
        self.m.model = 'test'
        self.m.embed = lambda batch: [[1, 0] if 'ticket' in s or s.startswith(self.m.query)
                                      else [0, 1] for s in batch]
        _, info = self.m.context('train', 13, recent=0, user_first=False)
        self.assertEqual(info['passages'], [1])

    def test_no_facts(self):
        self.m.add_turn('Transit cost fifteen', 'ok')
        self.m.add_turn('Bus status delayed', 'ok')
        self.m.add_turn('Bus route '+'padding '*80, 'ok')
        self.links = [{'from': '2.1', 'to': '1.1', 'type': 'because'}]
        before = self.m.context('fifteen', 40, recent=0)[0]
        self.build()
        self.assertEqual(self.m.context('fifteen', 40, recent=0)[0], before)
        seen = []
        self.m.model = 'test'
        self.m.embed = lambda batch: seen.extend(batch) or [[1, 0]]*len(batch)
        self.m.context('fifteen', 40, recent=0, facts=0)
        self.assertEqual(seen.count(self.m.query+'fifteen'), 1)
        self.assertEqual([s for s in seen if 'Transit' in s], [self.m.doc+'Transit cost fifteen'])

    @patch('agent_memory.llm.complete')
    def test_read_then_search(self, complete):
        self.m.add_turn('서울 강남구', 'ok')
        self.m.add_turn('filler '*100, 'ok')
        self.m.add_turn('ferry noon', 'ok')
        self.m.add_turn('last', 'fine')
        def reply(options, prompt, system, stats):
            self.assertIn('ferry noon', prompt)
            self.assertNotIn('강남구', prompt)
            self.assertTrue(prompt.endswith('\n\nQuestion: ferry'))
            stats['calls'] = 1
            return '1. "서울 강남구"\n- ab\n• ferry\n2) '+ 'x'*210+'\nignored'
        complete.side_effect = reply
        options = OPTIONS.copy()
        text, info = self.m.read_then_search('ferry', options, 36, 1)
        complete.assert_called_once()
        self.assertEqual(options, OPTIONS)
        self.assertEqual(info['usage'], {'calls': 1})
        self.assertEqual(info['searches'], ['서울 강남구', 'ferry', 'x'*200])
        self.assertIsNone(info['fallback'])
        self.assertEqual(info['first'], [5])
        self.assertIn(1, info['added'])
        self.assertLess(text.index('last'), text.index('서울'))
        self.assertLess(text.index('서울'), text.index('ferry'))
        self.assertEqual(text.count('Original passages:'), 1)
        self.assertEqual(text.count('ferry noon'), 1)
        self.assertLessEqual(tokens(text), 36)
        self.assertEqual(tokens(text), sum(info['layers'].values()))

    @patch('agent_memory.llm.complete', return_value='2) 40 hours rule\nunmatched words')
    def test_search_numbers_and_fill(self, complete):
        for i in range(6):
            self.m.add_turn(f'train note {i} '+'x'*20, 'ok')
        plain = self.m.context('train', 60, 0)[1]
        info = self.m.read_then_search('train', OPTIONS, 60, 0)[1]
        self.assertEqual(info['searches'], ['40 hours rule', 'unmatched words'])
        self.assertEqual(info['passages'], plain['passages'])

    @patch('agent_memory.llm.complete')
    def test_search_fallback(self, complete):
        self.m.add_turn('train station', 'padding '*100)
        for args in [(None, 20), ('train', -1), ('train', True)]:
            with self.assertRaises(ValueError):
                self.m.read_then_search(args[0], OPTIONS, args[1])
        complete.assert_not_called()
        complete.side_effect = [ValueError("offline\nretry"), "- a\n"""]
        for budget in (999, 1, 20, 20):
            complete.reset_mock()
            expected, plain = self.m.context('train', budget, 0)
            text, info = self.m.read_then_search('train', OPTIONS, budget, 0)
            self.assertEqual(text, expected)
            self.assertEqual({k: info[k] for k in plain}, plain)
            self.assertEqual(info['searches'], [])
            self.assertEqual(info['usage'], {})
            self.assertEqual(info['first'] + info['added'], plain['passages'])
            if budget == 20:
                complete.assert_called_once()
                self.assertTrue(info['fallback'])
                self.assertNotIn('\n', info['fallback'])
            else:
                complete.assert_not_called()
                self.assertIsNone(info['fallback'])

    def test_archive_and_budget(self):
        self.m.add_turn('Seoul address', '서울 강남구')
        self.m.add_turn('한글 '*160, '답 '*50)
        self.m.add_turn('  last  ', 'fine')
        full, _ = self.m.context('', 9999)
        self.assertIn('User:   last  ', full)
        self.assertIn('서울 강남구', full)
        text, info = self.m.context('Seoul', 40, recent=1)
        self.assertIn('Seoul address', text)
        self.assertTrue(info['passages'])
        self.assertIn('[…]', self.m.context('', 40)[0])
        for budget in range(tokens(full)+1):
            text, info = self.m.context('서울', budget)
            self.assertLessEqual(tokens(text), budget)
            self.assertEqual(tokens(text), sum(info['layers'].values()))

    def test_cli(self):
        def add(source):
            return subprocess.run([sys.executable, 'agent_memory.py', 'add', '--db', str(self.path),
                                   '--conversation', 'chat'], input=source, text=True, capture_output=True)
        first = 'Turn 1 - User\nHello\nTurn 1 - Agent\nHi\n'
        more = first+'Turn 2 - User\nOkay\nTurn 2 - Assistant\nYes\n'
        for source, n in [(first, 1), (first, 0), (more, 1)]:
            result = add(source)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['added'], n)
        for source in (first, more.replace('Hello', 'Bye')):
            result = add(source)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn('Traceback', result.stderr)
        self.assertEqual(self.m.stats()['turns'], 2)

    def replacement_graph(self, values, linked, assistants=(), extra=(), relations=()):
        facts = [dict(id=t, turn=t, key=str(t) if linked else 'gate', relation=relations[t-1] if relations else 'duration',
                      object=value, quote=value, speaker='assistant' if t in assistants else 'user')
                 for t, value in enumerate(values, 1)]
        pairs = [(t, t-1) for t in range(2, len(values)+1)] if linked else []
        links = [dict(src=a, dst=b, type='replaces') for a, b in pairs + list(extra)]
        with patch.object(self.m, '_facts', return_value=facts), patch.object(self.m, '_links', return_value=links):
            return self.m.graph()

    def test_restatement_values(self):
        same = [('shoe rack', 'shoe rack'), ('25', '25 titles'), ('three', '3 times'),
                ('about two hours each day', 'two hours each day'), ('nine months', 'nine months'),
                ('zero', '0'), ('20', 'twenty'), ('the', 'The'), ('서울', '서울 시')]
        changed = [('open', 'not open'), ('2 weeks', '2 weeks 3 days'), ('5 times', '10 times'),
                   ('Thursday', 'Friday'), ('$1.50', '$150'), ('3-2', '5-2'), ('3-2', '2-3'), ('5/6', '6/5'), ('서울', '부산'),
                   ('the', 'a'), ('about', 'about time'), ('2', '2 2'), ('open', "isn’t open")]
        changed += [('member', word + ' member') for word in
                    ('cancelled', 'canceled', 'former', 'formerly', 'previously', 'ex')]
        for linked in (False, True):
            for pair in same + changed:
                with self.subTest(pair=pair, linked=linked):
                    graph = self.replacement_graph(pair, linked)
                    self.assertEqual(graph['facts'][0].get('replacement'), pair[1] if pair in changed else None)
                    self.assertEqual(len(graph['links']), int(linked and pair in changed))

    def test_status_values(self):
        for relations in [('status', 'status'), ('status', 'duration'), ('duration', 'status')]:
            for linked in ((False, True) if relations[0] == relations[1] else (True,)):
                for old, new, changed in [('planned', 'planned but cancelled', True),
                                          ('in progress', 'in progress, delayed', True),
                                          ('in progress', 'the progress in', False)]:
                    with self.subTest(relations=relations, linked=linked, new=new):
                        graph = self.replacement_graph([old, new], linked, relations=relations)
                        self.assertEqual(graph['facts'][0].get('replacement'), new if changed else None)
                        self.assertEqual(len(graph['links']), int(linked and changed))

    def test_restatement_chain_and_return(self):
        for linked in (False, True):
            graph = self.replacement_graph(['three', '3 times', 'about three times', 'four', 'three'],
                                           linked, extra=[(1, 3), (5, 1)])
            self.assertEqual([f.get('superseded_by') for f in graph['facts']], [4, 4, 4, 5, None])
            self.assertEqual(len(graph['links']), 2 if linked else 0)

    def test_linked_change_takes_priority(self):
        days = 'Mondays, Wednesdays, and Fridays'
        facts = [dict(id=t, turn=t, key='class', relation='scheduled_for', object=value, speaker='user')
                 for t, value in [(3, '7:00 pm on ' + days), (7, days), (8, '6:00 pm')]]
        links = [dict(src=8, dst=t, type='replaces') for t in (3, 7)]
        with patch.object(self.m, '_facts', return_value=facts), patch.object(self.m, '_links', return_value=links):
            fact = self.m._evidence(8)[0][3]
        self.assertEqual((fact['superseded_by'], fact['replacement']), (8, '6:00 pm'))

    def test_replacement_speakers(self):
        for linked in (False, True):
            graph = self.replacement_graph(['Monday', 'Tuesday', 'Friday', 'Saturday', 'Sunday'],
                                           linked, assistants=(2, 4, 5), extra=[(3, 1)] if linked else [])
            self.assertEqual([f.get('superseded_by') for f in graph['facts']], [3, 3, None, 5, None])
            self.assertEqual(len(graph['links']), 3 if linked else 0)

    def test_amounts(self):
        self.build('Office amount 40 desks', 'Office amount 6 meeting rooms', 'Office amount 45 desks',
                   'Office amount 40 desks', 'Annex amount 50 desks')
        self.assertEqual([f.get('superseded_by') for f in self.m.graph()['facts']],
                         [3, None, 4, None, None])

    def test_amount_words_and_numbers(self):
        self.build('Plan amount three sessions', 'Plan amount five sessions',
                   'Plan amount $1,200.50', 'Plan amount 25%', 'Plan amount 30',
                   'Plan amount 책상 40개', 'Plan amount 회의실 6개', 'Plan amount 책상 45개')
        self.assertEqual([f.get('superseded_by') for f in self.m.graph()['facts']],
                         [2, None, 4, 5, None, 8, None, None])

    def test_preference_links(self):
        self.links = [{'from': '3.1', 'to': target, 'type': 'replaces'} for target in ('1.1', '2.1')]
        stats = self.build('Atlas is red', 'Atlas prefers blue', 'Atlas prefers green')
        self.assertEqual(stats['links'], 1)
        self.m.db.execute("INSERT INTO links VALUES('chat','3.1','replaces','1.1')")
        graph = self.m.graph()
        self.assertEqual(graph['links'], self.links[1:])
        self.assertNotIn('superseded_by', graph['facts'][0])
        self.assertEqual(graph['facts'][1]['replacement'], 'green')

    def test_long_import(self):
        from memory_dashboard import parse
        source = ''.join(f'Turn {i} - User\nHello\nTurn {i} - Agent\nHi\n' for i in range(1, 502))
        with self.assertRaisesRegex(ValueError, 'Use 1–500 paired turns in the demo format'):
            parse(source)
        result = subprocess.run([sys.executable, 'agent_memory.py', 'add', '--db', str(self.path),
                                 '--conversation', 'chat'], input=source, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.m.stats()['turns'], 501)
