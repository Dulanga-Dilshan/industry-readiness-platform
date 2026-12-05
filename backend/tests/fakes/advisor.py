"""A fake advisor gRPC server. Enforces the same secrets as the real one (x-service-secret on every
call, x-admin-key on admin calls) and records what the backend sent."""

import asyncio
import json

import grpc

from proto import advisor_pb2 as pb
from proto import advisor_pb2_grpc as pb_grpc

SECRET, ADMIN_KEY = "test-service-secret", "test-admin-key"
ADMIN = {"ReindexKnowledge", "SetModel", "GetModelConfig", "ListProviders", "ProbeProviders", "GetUsage"}


class _Auth(grpc.aio.ServerInterceptor):
    async def intercept_service(self, continuation, details):
        handler = await continuation(details)
        method = details.method.rsplit("/", 1)[-1]

        def deny(code, msg):
            async def unary(request, context):
                await context.abort(code, msg)
            return grpc.unary_unary_rpc_method_handler(unary)

        md = dict(details.invocation_metadata or ())
        if md.get("x-service-secret") != SECRET:
            return deny(grpc.StatusCode.UNAUTHENTICATED, "bad service secret")
        if method in ADMIN and md.get("x-admin-key") != ADMIN_KEY:
            return deny(grpc.StatusCode.PERMISSION_DENIED, "bad admin key")
        return handler


class FakeAdvisor(pb_grpc.AdvisorServiceServicer):
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = [
            ("status", {"text": "thinking"}), ("token", {"text": "Hello "}), ("token", {"text": "world"}),
            ("done", {}),
        ]
        self.hang = False  # keep the stream open (for cancellation tests)
        self.cancelled = asyncio.Event()
        self.asks: list[pb.AskRequest] = []
        self.comparisons: list[pb.CompareCvRequest] = []
        self.profiles: list[pb.UserProfile] = []
        self.deleted: list[str] = []
        self.model_updates: list[pb.SetModelRequest] = []
        self.fail_profile = False
        self.reject_set_model = False

    async def Ask(self, request, context):
        self.asks.append(request)
        finished = False
        try:
            for kind, data in self.events:
                yield pb.AskEvent(type=kind, data_json=json.dumps(data))
            if self.hang:
                await asyncio.sleep(30)
            finished = True
        finally:
            if not finished:  # cancelled or closed by gRPC at any point, including mid-write
                self.cancelled.set()

    async def UpsertUserProfile(self, request, context):
        if self.fail_profile:
            await context.abort(grpc.StatusCode.UNAVAILABLE, "down")
        self.profiles.append(request)
        return pb.Ack(ok=True)

    async def CompareCv(self, request, context):
        self.comparisons.append(request)
        return pb.CompareCvResult(overall_score=72, missing=["SQL"], changes=["Clarify your project role"],
                                  suggestions=["Build a SQL project"])

    async def DeleteUser(self, request, context):
        self.deleted.append(request.user_id)
        return pb.Ack(ok=True, message="deleted")

    async def GetStatus(self, request, context):
        return pb.Status(version="0.1.0", index_state="ready", kb_chunks=10, enabled_providers=["fake"])

    async def GetModelConfig(self, request, context):
        return pb.ModelConfig(tiers=[pb.TierOrder(tier="small", providers=["fake"])],
                              providers=[pb.ProviderInfo(name="fake", enabled=True)])

    async def SetModel(self, request, context):
        if self.reject_set_model:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "unknown provider 'nope'")
        self.model_updates.append(request)
        return pb.ModelConfig(tiers=[pb.TierOrder(tier=request.tier, providers=list(request.order))])

    async def ListProviders(self, request, context):
        return pb.ProviderList(providers=[pb.ProviderInfo(name="fake", enabled=True)])

    async def ProbeProviders(self, request, context):
        return pb.ProbeResult(entries=[pb.ProbeEntry(name="fake", streaming_ok=True, tools_ok=True)])

    async def GetUsage(self, request, context):
        return pb.UsageReport(rows=[pb.UsageRow(provider="fake", agent="writer", requests=3)], reroutes=1)

    async def ReindexKnowledge(self, request, context):
        return pb.Ack(ok=True, message='{"state": "ready"}')


async def start_fake_advisor() -> tuple[grpc.aio.Server, FakeAdvisor, str]:
    server = grpc.aio.server(interceptors=[_Auth()])
    servicer = FakeAdvisor()
    pb_grpc.add_AdvisorServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    return server, servicer, f"127.0.0.1:{port}"
