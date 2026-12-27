# Dashboard

[Back to the README](../README.md)

Run `python3 dashboard.py` in the project directory and open [the editor](http://127.0.0.1:8765). Native Python reads exported environment variables. It does not load `.env` automatically. The Docker host addresses in `.env.example` are intended for containers. Stop the server with Ctrl+C. Use it on a trusted local machine.

## Generate before review

Choose a model source and verify its endpoint. For cloud providers enter a session key or leave it blank to use the configured server key. Click **Load models** and choose a model, or enter a model ID directly. Write a prompt and click **Generate**.

| Model source | Default endpoint | Authentication |
|---|---|---|
| [Google Gemini](https://ai.google.dev/api/generate-content) | https://generativelanguage.googleapis.com/v1beta | GEMINI_API_KEY |
| [Anthropic Claude](https://platform.claude.com/docs/en/api/messages/create) | https://api.anthropic.com/v1 | ANTHROPIC_API_KEY |
| Hugging Face Inference Providers | https://router.huggingface.co/v1 | HF_TOKEN |
| OpenAI-compatible API | https://api.openai.com/v1 | API_KEY |
| Local OpenAI-compatible | http://127.0.0.1:1234/v1 | None |

Use a base URL without a model name or operation suffix. Each endpoint must implement the selected provider’s protocol. Local addresses must be HTTP loopback or the exact configured local endpoint. Session keys clear when the source or endpoint changes. Server keys apply only to the matching provider and configured base. **Save loadout** excludes provider settings. To change startup defaults edit .env, including LLM_PROVIDER and a matching LLM_MODEL. Clear LLM_MODEL to select from the model list.
- Local OpenAI-compatible servers use a loopback HTTP base URL including the API prefix, for example `http://127.0.0.1:1234/v1`.
- API mode uses an HTTPS OpenAI-compatible base URL and a bearer key. Verify the host before loading models or generating. Both actions send the key to that host. Generation sends your prompt and any active Behavior instructions and may incur charges. The dashboard does not save the key, prompt or generated text to the loadout. Post-generation security checks cannot protect prompts sent to a provider.
- Hugging Face mode uses the OpenAI-compatible Inference Providers router. Enter a Hugging Face token and a model ID available through the router. Requests leave the local machine and may incur provider charges.

Generation alone is the default. Turn on **Apply agent chain after generation** to validate the current links, apply the enabled Behavior profile as system instructions, generate once and review the resulting text. Timings separate model response time from review time. Edit the draft and click **Run review** to check it again without another model call.


## Optimize context before generation

Turn on **Optimize context before generation** independently of review. Paste blank-line-separated notes and pin important paragraphs with a leading `! `. Choose an estimated input budget and click **Preview model input** to inspect the user message before generation. The **Context Optimizer** summary shows estimated tokens before and after, tokens saved, percentage reduction, changed paragraph numbers and preprocessing time. Save loadout stores preferences without saving note text.

The dashboard is split into three pages: **Generate** for model requests and generation-time context settings, **Context Optimizer** for file-based optimization tests without an LLM call, and **Review & Agents** for draft review and agent-chain editing. Use **Test Context Optimizer** to load a local `.txt` or Markdown file and run optimization without generating a response or contacting an LLM. Enter the test instruction, run the test, and inspect the optimized text and token savings. The repository includes a token-heavy example at [tests/context_optimizer_demo.txt](../tests/context_optimizer_demo.txt).

For conversation-memory testing, use [tests/conversation_memory_demo.txt](../tests/conversation_memory_demo.txt). It contains 22 labeled User/Agent turns with facts introduced early and referenced in later follow-ups.

The [context optimizer](../preprocessing/context_optimizer/README.md) uses keyword overlap, duplicate removal and optional sentence extraction. It keeps the request and pinned notes intact. If those or the system instructions exceed the estimated budget, generation stops. With optimization off, reference notes are ignored.

## Conversation memory

Enable **Optimize context before generation**, then open **Conversation memory**. Both strategies start off. Enable either one or both for hybrid memory. Save loadout persists the switches and limits. Memory works independently of the post-generation checks.

| Strategy | Default cap | Selection |
|---|---|---|
| [Sliding window](../preprocessing/sliding_window/README.md) | 20 messages and 4,096 estimated tokens | Latest complete user and assistant pairs |
| [Dictionary summary](../preprocessing/dictionary_summary/README.md) | 1,024 estimated tokens | Latest explicit user facts such as `Project: Atlas` from outside the window |

The shared 2,048-token input budget takes priority. The optimizer protects the current request, system instructions and pinned notes, then allocates space to recent pairs, older facts and optional reference notes in that order. Raise the overall budget if your model allows more. The preview shows estimated tokens, retained pairs, dictionary entries and the assembled user message.

Try generating with `Project: Atlas` on its own line in the first prompt. Enter a follow-up question and preview the input. History begins when memory is enabled. The dashboard records original prompts and generated replies, excluding held turns, manual edits and separate reference notes. Switching off memory pauses collection and use. Clear history removes the current model’s turns.

By default history lives in the tab until reload. The optional browser persistence checkbox saves raw turns unencrypted in local storage. The dashboard keeps up to 500 turns and about 600 KB per provider, endpoint and model. The browser sends retained history to the dashboard for selection. The chosen model receives the selected context. Clear history before sharing a device or changing accounts at the same endpoint.

## Edit the review chain

Drag a box by its dotted handle or focus the handle and press the arrow keys. Positions control appearance. Links control when each agent runs.

- Click a right dot, then the next box’s left dot. Click a line to delete it. Clear links starts a custom chain with the boxes in place.
- For a split, connect LLM draft to Security, Security to both Behavior and Facts, then each of those to Report. Choose Parallel to run independent checks in the same stage concurrently. Sequential runs them one at a time.
- Connect every enabled box. Blocking checks must come first. Run review and Save loadout reject cycles and incomplete chains. Auto layout restores automatic links and positions.
- Save loadout stores positions and custom links in settings.json. Normal CLI reviews use saved links. Explicit agent selection with --agent runs just the selected agents independently of the saved chain. Each check reads the same draft. Links schedule reviews and do not pass rewritten text between models.

1. Toggle agents on their cards. In automatic mode, use the arrow buttons to move agents within the same priority group. Blocking agents stay first.
2. Choose Sequential or Parallel. The diagram updates immediately. Click a diagram node or Edit rules to change JSON, then Apply changes.
3. Run review tests the current selections against the draft and local evidence without saving. The displayed time measures the review call. The draft stays out of the saved configuration.
4. Save loadout updates settings.json, enabled flags in manifests and agent config files. Reset changes restores the last loaded or saved settings. Reload after external file edits.

The editor controls explicit reviews. Normal generation still skips review by default.
