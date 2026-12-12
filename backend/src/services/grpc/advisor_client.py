"""Advisor gRPC client. Every call carries `x-service-secret`; admin calls also `x-admin-key`.

The `user_id` for Ask/Upsert/Delete is always passed in by the caller from the authenticated
session (never from a request body).
"""

import logging

import grpc
from google.protobuf.json_format import MessageToDict

from core.exceptions import AppError
from proto import advisor_pb2 as pb
from proto import advisor_pb2_grpc as pb_grpc

log = logging.getLogger(__name__)


class AdvisorUnavailable(Exception):
    """The advisor could not be reached, timed out, or answered with an error."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


def _to_dict(message) -> dict:
    return MessageToDict(message, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)


class AdvisorClient:
    def __init__(self, target: str, service_secret: str, admin_key: str) -> None:
        self._channel = grpc.aio.insecure_channel(target)
        self._stub = pb_grpc.AdvisorServiceStub(self._channel)
        self._secret = service_secret
        self._admin = admin_key

    async def close(self) -> None:
        await self._channel.close()

    def _md(self, admin: bool = False) -> tuple[tuple[str, str], ...]:
        md = (("x-service-secret", self._secret),)
        return md + (("x-admin-key", self._admin),) if admin else md

    async def _call(self, rpc, request, *, admin: bool = False, timeout: float = 15.0):
        try:
            return await rpc(request, metadata=self._md(admin), timeout=timeout)
        except grpc.aio.AioRpcError as exc:
            if exc.code() == grpc.StatusCode.INVALID_ARGUMENT:  # the advisor rejected the input
                raise AppError(exc.details() or "rejected by advisor", code="advisor_rejected", status_code=422) from exc
            retryable = exc.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED)
            raise AdvisorUnavailable(f"{exc.code().name}: {exc.details()}", retryable=retryable) from exc

    # --- health / status -------------------------------------------------------------------
    async def get_status(self, timeout: float = 5.0) -> dict:
        return _to_dict(await self._call(self._stub.GetStatus, pb.Empty(), timeout=timeout))

    async def check_health(self, timeout: float) -> None:
        await self.get_status(timeout)

    # --- student side ----------------------------------------------------------------------
    async def compare_cv(self, *, job_description: str, cv_text: str, job_title: str,
                         job_skills: list[str], profile: dict | None) -> dict:
        request = pb.CompareCvRequest(job_description=job_description, cv_text=cv_text,
                                      job_title=job_title, job_skills=job_skills)
        if profile is not None:
            request.profile.CopyFrom(pb.UserProfile(**profile))
        try:
            return _to_dict(await self._call(self._stub.CompareCv, request, timeout=120))
        except AdvisorUnavailable as exc:
            raise AppError("CV comparison is temporarily unavailable for this posting.",
                           code="cv_comparison_unavailable", status_code=503) from exc

    def ask(self, *, user_id: str, session_id: str, question: str, turns: list[dict],
            remember: bool | None = None, timeout: float = 180.0, profile: dict | None = None):
        """Returns the grpc.aio call object: iterate it, and call .cancel() to stop the advisor."""
        req = pb.AskRequest(
            question=question, user_id=user_id, session_id=session_id,
            turns=[pb.Turn(role=t["role"], content=t["content"]) for t in turns],
        )
        if remember is not None:
            req.remember = remember
        if profile is not None:
            req.profile.CopyFrom(pb.UserProfile(user_id=user_id, **profile))
        return self._stub.Ask(req, metadata=self._md(), timeout=timeout)

    async def upsert_profile(self, *, user_id: str, program_id: str, current_semester: str | None,
                             target_cluster: str | None, skills: list[str], goals: list[str],
                             constraints: list[str], institution_id: str = "", curriculum_version: str = "") -> None:
        profile = pb.UserProfile(
            user_id=user_id, program_id=program_id, current_semester=current_semester or "",
            target_cluster=target_cluster or "", self_assessed_skills=skills, goals=goals,
            constraints=constraints, institution_id=institution_id, curriculum_version=curriculum_version,
        )
        # Until consent is built, nothing may be remembered (plan decision J).
        profile.consent["store_memory"] = False
        await self._call(self._stub.UpsertUserProfile, profile)

    async def delete_user(self, user_id: str) -> None:
        await self._call(self._stub.DeleteUser, pb.DeleteUserRequest(user_id=user_id))

    # --- admin -----------------------------------------------------------------------------
    async def get_model_config(self) -> dict:
        return _to_dict(await self._call(self._stub.GetModelConfig, pb.Empty(), admin=True))

    async def set_model(self, *, tier: str | None = None, order: list[str] | None = None,
                        provider: str | None = None, enabled: bool | None = None,
                        personal_data_ok: bool | None = None) -> dict:
        req = pb.SetModelRequest(tier=tier or "", order=order or [], provider=provider or "")
        if enabled is not None:
            req.enabled = enabled
        if personal_data_ok is not None:
            req.personal_data_ok = personal_data_ok
        return _to_dict(await self._call(self._stub.SetModel, req, admin=True))

    async def list_providers(self) -> dict:
        return _to_dict(await self._call(self._stub.ListProviders, pb.Empty(), admin=True))

    async def probe_providers(self, providers: list[str] | None = None) -> dict:
        req = pb.ProbeRequest(providers=providers or [])
        return _to_dict(await self._call(self._stub.ProbeProviders, req, admin=True, timeout=120.0))

    async def get_usage(self, since_seconds: int = 0) -> dict:
        req = pb.UsageRequest(since_seconds=since_seconds)
        return _to_dict(await self._call(self._stub.GetUsage, req, admin=True))

    async def reindex_knowledge(self) -> dict:
        ack = await self._call(self._stub.ReindexKnowledge, pb.Empty(), admin=True, timeout=300.0)
        return _to_dict(ack)


