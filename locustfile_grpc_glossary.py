"""
Locust tests for gRPC Glossary service (without GetGraph).
Covers: ListTerms, GetTerm, UpsertTerm, DeleteTerm.

Usage (example):
  cd ~/Testing
  # make sure server.generated is importable (see NOTES below)
  export PYTHONPATH=~/Testing/grpc-glossary
  source .venv_locust/bin/activate   # or your venv
  locust -f locustfile_grpc_glossary.py --host localhost:50051
"""

import os
import sys
import time
import random
import string
from typing import Optional

from locust import User, task, between, events
import grpc

# Try to import generated protos. If import fails, try to add common candidate paths.
def _import_protos():
    try:
        # prefer package-style import (when running with PYTHONPATH pointing to grpc-glossary)
        from server.generated import glossary_pb2, glossary_pb2_grpc
        return glossary_pb2, glossary_pb2_grpc
    except Exception:
        # Try adding likely locations relative to this file
        base = os.path.dirname(os.path.abspath(__file__))  # ~/Testing
        candidates = [
            os.path.join(base, "grpc-glossary", "server"),  # ~/Testing/grpc-glossary/server
            os.path.join(base, "grpc-glossary"),            # ~/Testing/grpc-glossary
            os.path.join(base, "server"),                   # if you run inside grpc-glossary
            base,
        ]
        for p in candidates:
            if p not in sys.path:
                sys.path.insert(0, p)
        try:
            # try both import styles
            from server.generated import glossary_pb2, glossary_pb2_grpc
            return glossary_pb2, glossary_pb2_grpc
        except Exception:
            try:
                # fallback: direct module names if generated sits directly in path
                import glossary_pb2 as glossary_pb2
                import glossary_pb2_grpc as glossary_pb2_grpc
                return glossary_pb2, glossary_pb2_grpc
            except Exception as e:
                raise ImportError(
                    "Cannot import generated proto modules. "
                    "Make sure you've run ./scripts/generate_proto.sh and that "
                    "PYTHONPATH includes the grpc-glossary folder (export PYTHONPATH=~/Testing/grpc-glossary). "
                    f"Underlying error: {e}"
                )

glossary_pb2, glossary_pb2_grpc = _import_protos()


# -----------------------
# Helpers
# -----------------------
def random_id(prefix="term", length=6) -> str:
    s = "".join(random.choices(string.ascii_lowercase + string.digits, k=length))
    return f"{prefix}-{s}"


def fire_grpc_event(name: str, start: float, exception: Optional[Exception], resp=None):
    """Fire a Locust event for gRPC call."""
    elapsed_ms = int((time.time() - start) * 1000)
    resp_len = 0
    try:
        if resp is not None:
            # try SerializeToString length if available
            if hasattr(resp, "SerializeToString"):
                resp_len = len(resp.SerializeToString())
            else:
                resp_len = len(str(resp))
    except Exception:
        resp_len = 0

    events.request.fire(
        request_type="gRPC",
        name=name,
        response_time=elapsed_ms,
        response_length=resp_len,
        exception=exception,
    )


# -----------------------
# Locust user
# -----------------------
class GlossaryGrpcUser(User):
    """
    Locust user for gRPC Glossary (no GetGraph).
    Behavior:
      - on_start: create one stable term for this virtual user
      - tasks: ListTerms (3), GetTerm (2), UpsertTerm (1), Delete+Recreate (1)
    """
    wait_time = between(1, 3)

    def on_start(self):
        # connect to gRPC host (self.host will be like "localhost:50051")
        # Locust supplies host as passed in CLI (--host). For gRPC we expect "hostname:port" (no scheme).
        target = self.host
        # If user passed http://... remove scheme
        target = target.replace("http://", "").replace("https://", "")
        self.channel = grpc.insecure_channel(target)
        self.stub = glossary_pb2_grpc.GlossaryServiceStub(self.channel)

        # create a stable term for read/update/delete tasks
        self.term_id = random_id("init")
        self._upsert_term(self.term_id)

    def on_stop(self):
        try:
            self.channel.close()
        except Exception:
            pass

    # --------------
    # internal helpers
    # --------------
    def _upsert_term(self, term_id: str) -> None:
        start = time.time()
        try:
            term = glossary_pb2.Term(
                id=term_id,
                title=f"Locust {term_id}",
                definition="Auto-created for load test",
                tags=["locust", "grpc"],
            )
            resp = self.stub.UpsertTerm(glossary_pb2.UpsertTermRequest(term=term))
            fire_grpc_event("UpsertTerm", start, None, resp)
        except grpc.RpcError as e:
            fire_grpc_event("UpsertTerm", start, e, None)

    # ----------------
    # tasks
    # ----------------
    @task(3)
    def list_terms(self):
        start = time.time()
        try:
            resp = self.stub.ListTerms(glossary_pb2.ListTermsRequest(query="", tag=""))
            fire_grpc_event("ListTerms", start, None, resp)
        except grpc.RpcError as e:
            fire_grpc_event("ListTerms", start, e, None)

    @task(2)
    def get_term(self):
        # often query our stable term; occasionally random id
        if random.random() < 0.8:
            query_id = self.term_id
        else:
            query_id = random.choice(["grpc", "rest", "api", "http", "json", random_id("r")])
        start = time.time()
        try:
            resp = self.stub.GetTerm(glossary_pb2.GetTermRequest(id=query_id))
            fire_grpc_event("GetTerm", start, None, resp)
        except grpc.RpcError as e:
            # treat NOT_FOUND as expected/OK (do not mark as exception)
            if e.code() == grpc.StatusCode.NOT_FOUND:
                fire_grpc_event("GetTerm", start, None, None)
            else:
                fire_grpc_event("GetTerm", start, e, None)

    @task(1)
    def upsert_term(self):
        # create new term (unique)
        new_id = random_id("u")
        start = time.time()
        try:
            term = glossary_pb2.Term(
                id=new_id,
                title=f"Upsert {new_id}",
                definition="Created by locust upsert",
                tags=["locust"],
            )
            resp = self.stub.UpsertTerm(glossary_pb2.UpsertTermRequest(term=term))
            fire_grpc_event("UpsertTerm", start, None, resp)
        except grpc.RpcError as e:
            fire_grpc_event("UpsertTerm", start, e, None)

    @task(1)
    def delete_and_recreate(self):
        # delete current stable term (may be NOT_FOUND) and recreate a new stable term
        start = time.time()
        try:
            resp = self.stub.DeleteTerm(glossary_pb2.DeleteTermRequest(id=self.term_id))
            fire_grpc_event("DeleteTerm", start, None, resp)
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.NOT_FOUND:
                # ok
                fire_grpc_event("DeleteTerm", start, None, None)
            else:
                fire_grpc_event("DeleteTerm", start, e, None)

        # recreate fresh stable term
        self.term_id = random_id("re")
        self._upsert_term(self.term_id)
