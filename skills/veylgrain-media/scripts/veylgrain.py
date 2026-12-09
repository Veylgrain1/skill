"""Veylgrain media client and CLI. Requires Python 3.10+, standard library only."""

import argparse
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
import http.client
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from typing import Any, Iterator
from urllib.parse import urlsplit
from uuid import uuid4


MEDIA = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
    ".gif": "image/gif", ".avif": "image/avif", ".mp3": "audio/mpeg", ".wav": "audio/wav",
    ".flac": "audio/flac", ".m4a": "audio/mp4", ".mp4": "video/mp4", ".mov": "video/quicktime",
    ".webm": "video/webm",
}
TERMINAL = {"succeeded", "failed"}


class ApiError(RuntimeError):
    def __init__(self, status: int, code: str, message: str, retry_after: str | None):
        super().__init__(f"HTTP {status} · {code}: {message}" + (f" (Retry-After: {retry_after})" if retry_after else ""))
        self.status, self.code, self.retry_after = status, code, retry_after


def credits(value: object) -> float:
    try:
        amount = Decimal(str(value))
        if (amount.is_finite() and 0 <= amount <= 900719925474 and
                amount == amount.quantize(Decimal("0.0001")) and Decimal(str(float(amount))) == amount):
            return float(amount)
    except (ValueError, InvalidOperation, OverflowError):
        pass
    raise ValueError("Use a non-negative credit limit with up to four decimal places.")


def resource(value: str, prefix: str = "") -> str:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,159}", value) or not value.startswith(prefix):
        raise ValueError("Invalid resource identifier.")
    return value


class Veylgrain:
    def __init__(self, origin: str | None = None, api_key: str | None = None):
        self.address = urlsplit(origin if origin is not None else os.environ.get("VEYLGRAIN_URL", ""))
        self._key = api_key if api_key is not None else os.environ.get("VEYLGRAIN_KEY")
        local = self.address.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not self.address.hostname or self.address.path not in {"", "/"} or self.address.username is not None or
                self.address.password is not None or self.address.query or self.address.fragment or
                not (self.address.scheme == "https" or (local and self.address.scheme == "http"))):
            raise ValueError("Set VEYLGRAIN_URL to an HTTPS site origin, or use HTTP on localhost.")

    @contextmanager
    def _http(self, endpoint: str, *, private: bool = False, data: Any = None,
              headers: dict | None = None, writer=None, timeout: float = 105) -> Iterator[http.client.HTTPResponse]:
        connection = http.client.HTTPSConnection if self.address.scheme == "https" else http.client.HTTPConnection
        if private and not self._key:
            raise ValueError("Set VEYLGRAIN_KEY for this private operation.")
        request_headers = dict(headers or {})
        if private:
            request_headers["Authorization"] = "Bearer " + self._key
        conn = connection(self.address.hostname, self.address.port, timeout=timeout)
        try:
            if writer:
                conn.putrequest("POST", endpoint)
                for name, value in request_headers.items():
                    conn.putheader(name, value)
                conn.endheaders()
                writer(conn)
            else:
                body = None if data is None else json.dumps(data, allow_nan=False).encode()
                if body is not None:
                    request_headers["Content-Type"] = "application/json"
                conn.request("GET" if body is None else "POST", endpoint, body=body, headers=request_headers)
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                try:
                    error = json.loads(response.read(8192)).get("error", {})
                except (ValueError, AttributeError):
                    error = {}
                raise ApiError(response.status, error.get("code", "request_failed"),
                               error.get("message", "Request failed."), response.getheader("Retry-After"))
            yield response
        finally:
            conn.close()

    def _json(self, path: str, **options) -> dict:
        with self._http(path, **options) as response:
            return json.load(response)

    def models(self) -> dict:
        return self._json("/v1/models")

    def model(self, model: str, operation: str | None = None) -> dict:
        return self._json("/v1/models/" + resource(model) + ("?operation=" + resource(operation) if operation else ""))

    def schema(self, model: str, operation: str | None = None) -> dict:
        return self._json("/v1/models/" + resource(model) + "/schema" + ("?operation=" + resource(operation) if operation else ""))

    def quote(self, model: str, parameters: dict | None = None, quantity: int = 1, *, operation: str | None = None) -> dict:
        params = parameters or {}
        owned = any(isinstance(values, list) and any(isinstance(v, str) and v.startswith(("file_", "ast_"))
                                                      for v in values) for values in params.values())
        body = {"model": model, "parameters": params, "quantity": quantity}
        if operation is not None:
            body["operation"] = operation
        return self._json("/v1/quotes", data=body, private=owned)

    def balance(self) -> dict:
        return self._json("/v1/credits", private=True)

    def create(self, model: str, prompt: str = "", *, max_credits: float, request_id: str,
               parameters: dict | None = None, operation: str | None = None) -> dict:
        if not re.fullmatch(r"[!-~]{1,128}", request_id):
            raise ValueError("Supply a unique request ID for the intended generation.")
        body = {"model": model, "parameters": parameters or {}, "max_credits": credits(max_credits)}
        if operation is not None:
            body["operation"] = operation
        if prompt:
            body["prompt"] = prompt
        return self._json("/v1/generations", private=True, data=body, headers={"Idempotency-Key": request_id})

    def generation(self, job: str, *, timeout: float = 60) -> dict:
        return self._json("/v1/generations/" + resource(job, "gen_"), private=True, timeout=timeout)

    def wait(self, job: str, timeout: float = 960, interval: float = 3) -> dict:
        """Return the latest status if the local wait ends before the task finishes."""
        if not all(math.isfinite(n) and n > 0 for n in (timeout, interval)):
            raise ValueError("Set positive polling timeout and interval in seconds.")
        deadline = time.monotonic() + timeout
        result = None
        while time.monotonic() < deadline:
            delay = interval
            try:
                result = self.generation(job, timeout=max(0.001, min(60, deadline - time.monotonic())))
                if result["status"] in TERMINAL:
                    return result
            except ApiError as exc:
                if exc.status not in {429, 500, 502, 503, 504, 524}:
                    raise
                if exc.retry_after and exc.retry_after.isdecimal():
                    delay = max(interval, int(exc.retry_after))
            except TimeoutError:
                pass
            time.sleep(max(0, min(delay, deadline - time.monotonic())))
        if result is not None:
            return result
        raise TimeoutError("Polling ended before a status arrived. Resume generation " + job + ".")

    def upload(self, source: str | Path) -> dict:
        path = Path(source).resolve(strict=True)
        mime = MEDIA.get(path.suffix.lower())
        if not mime or not path.is_file():
            raise ValueError("Select a supported image, audio or video file.")
        limit = {"image": 20, "audio": 32, "video": 100}[mime.split("/")[0]] * 1024 * 1024
        boundary = "Veylgrain" + uuid4().hex
        name = re.sub(r"[^A-Za-z0-9_. -]", "_", path.name)
        head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                f"Content-Type: {mime}\r\n\r\n").encode("ascii")
        tail = f"\r\n--{boundary}--\r\n".encode("ascii")
        with path.open("rb") as file:
            size = os.fstat(file.fileno()).st_size
            if not 0 < size <= limit:
                raise ValueError(f"File size exceeds the {mime} limit or is empty.")

            def write(conn):
                conn.send(head)
                remaining = size
                while remaining:
                    piece = file.read(min(64 * 1024, remaining))
                    if not piece:
                        raise OSError("Source changed during upload.")
                    conn.send(piece)
                    remaining -= len(piece)
                conn.send(tail)

            return self._json("/v1/uploads", private=True, writer=write, timeout=300, headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Content-Length": str(len(head) + size + len(tail)),
            })

    def download(self, asset: str, destination: str | Path) -> Path:
        asset = resource(asset, "ast_")
        destination = Path(destination)
        target = destination.parent.resolve(strict=True) / destination.name
        if os.path.lexists(target):
            raise FileExistsError(f"Destination already exists: {target}")
        with self._http("/v1/assets/" + asset + "/content?download=1", private=True, timeout=300) as response:
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".veylgrain-", delete=False) as output:
                temporary = Path(output.name)
                try:
                    shutil.copyfileobj(response, output)
                    length = response.getheader("Content-Length")
                    if length is not None and output.tell() != int(length):
                        raise OSError("Incomplete download.")
                    output.close()
                    os.link(temporary, target)
                finally:
                    output.close()
                    temporary.unlink(missing_ok=True)
        return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    discover = commands.add_parser("discover", help="Search the public model catalog")
    discover.add_argument("--type", choices=["image", "video"])
    discover.add_argument("--query", default="")
    spec = commands.add_parser("spec", help="Read model settings or its generation request schema")
    spec.add_argument("model")
    spec.add_argument("--operation", help="Operation key from the model's operations list")
    spec.add_argument("--schema", action="store_true", help="Return the generation JSON Schema")
    commands.add_parser("balance", help="Read this account's credits")
    quote = commands.add_parser("quote", help="Estimate credits for model settings")
    quote.add_argument("--quantity", type=int, default=1)
    run = commands.add_parser("run", help="Submit one authorized generation")
    for command in (quote, run):
        command.add_argument("model")
        command.add_argument("--operation", help="Operation key from the model's operations list")
        command.add_argument("--parameters", default="{}", help="Model-specific JSON object")
    run.add_argument("--prompt", default="", help="Required for models with a text prompt")
    run.add_argument("--request-id", required=True, help="Unique per intended job; reuse only for its exact retry")
    run.add_argument("--max-credits", required=True, type=credits)
    resume = commands.add_parser("resume", help="Read or wait for an existing task")
    resume.add_argument("job")
    for command in (resume, run):
        command.add_argument("--wait", type=int, default=0, metavar="SECONDS",
                             help="Poll up to this many seconds and return the latest task status")
    commands.add_parser("upload", help="Upload one selected reference file").add_argument("source", type=Path)
    download = commands.add_parser("download", help="Save an owned result to a new file")
    download.add_argument("asset")
    download.add_argument("destination", type=Path)
    args = parser.parse_args()
    if getattr(args, "wait", 0) < 0:
        parser.error("--wait must be non-negative.")
    client = Veylgrain()
    if args.command in {"quote", "run"}:
        params = json.loads(args.parameters)
        if not isinstance(params, dict):
            parser.error("--parameters must be a JSON object.")
    if args.command == "discover":
        data = client.models()["data"]
        result = {"data": [{k: model[k] for k in ("id", "name", "type", "provider", "unit", "credits", "operations")}
                           for model in data if (not args.type or model["type"] == args.type) and
                           args.query.lower() in " ".join(model[k] for k in ("id", "name", "provider")).lower()]}
    elif args.command == "spec":
        result = client.schema(args.model, args.operation) if args.schema else client.model(args.model, args.operation)
    elif args.command == "quote":
        result = client.quote(args.model, params, args.quantity, operation=args.operation)
    elif args.command == "balance":
        result = client.balance()
    elif args.command == "upload":
        result = client.upload(args.source)
    elif args.command == "download":
        result = {"id": args.asset, "path": str(client.download(args.asset, args.destination))}
    elif args.command == "run":
        result = client.create(args.model, args.prompt, max_credits=args.max_credits, request_id=args.request_id,
                               parameters=params, operation=args.operation)
        if args.wait and result["status"] not in TERMINAL:
            print("Generation " + result["id"], file=sys.stderr, flush=True)
            try:
                result = client.wait(result["id"], args.wait)
            except TimeoutError:
                # The accepted submission still gives the caller a resumable task ID.
                pass
    else:
        result = client.wait(args.job, args.wait) if args.wait else client.generation(args.job)
    print(json.dumps(result, ensure_ascii=True))
    return 2 if result.get("status") == "failed" else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ApiError, OSError, ValueError, http.client.HTTPException) as exc:
        sys.exit(str(exc))
