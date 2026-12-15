"""Validate the visual chain and group independent agents into execution stages."""


def stages(names, agents, links):
    nodes = {"$draft", "$report", *names}
    parents = {key: set() for key in nodes}
    if not isinstance(links, list):
        raise ValueError("Expected a list of links")
    for edge in links:
        if not isinstance(edge, list) or len(edge) != 2:
            raise ValueError("Expected a source and destination")
        a, b = edge
        if a not in nodes or b not in nodes or a == "$report" or b == "$draft" or a in parents[b]:
            raise ValueError("Invalid or repeated link")
        parents[b].add(a)
    sources = set().union(*parents.values())
    if sources != nodes - {"$report"} or any(not parents[n] for n in nodes - {"$draft"}):
        raise ValueError("Connect every active box from Draft through to Report")
    done = {"$draft"}
    layers = []
    while len(done) <= len(names):
        ready = [n for n in names if n not in done and parents[n] <= done]
        if not ready:
            raise ValueError("Remove the loop in the chain")
        if any(agents[n]["blocking"] for n in names if n not in done):
            if len(ready) != 1 or not agents[ready[0]]["blocking"]:
                raise ValueError("Connect blocking agents first, before branching")
            if any(parents[n] & done for n in nodes - done - set(ready)):
                raise ValueError("Remove links that bypass a blocking agent")
        layers.append(ready)
        done.update(ready)
    return layers
