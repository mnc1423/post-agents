"""Use the private optimizer service when configured, otherwise run locally."""
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def optimize(prompt, context, **options):
    url = os.getenv("OPTIMIZER_URL")
    if not url:
        from preprocessing.context_optimizer import optimize as local_optimize
        return local_optimize(prompt, context, **options)

    # Send only optimizer inputs, never the dashboard loadout or provider credentials.
    payload = dict(prompt=prompt, context=context, **options)
    request = Request(url.rstrip("/") + "/optimize",
                      data=json.dumps(payload, ensure_ascii=False).encode(),
                      headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        with error:
            if error.code == 400:
                raise ValueError(json.load(error)["error"]) from error
            raise OSError(f"Token optimizer returned HTTP {error.code}") from error
    except OSError as error:
        raise OSError("Token optimizer unavailable. Check the optimizer service or disable optimization.") from error
