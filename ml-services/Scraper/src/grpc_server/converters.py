"""Turn service objects into protobuf messages (gRPC) or plain dicts (REST)."""
from datetime import timezone
import hashlib

from classifier.classifier import CLASSIFIER_VERSION
from classifier.extraction import EXTRACTION_VERSION
from classifier.taxonomy import active
from classifier.taxonomy.runtime import key as normalize

from google.protobuf.timestamp_pb2 import Timestamp

from .proto import jobs_pb2 as pb


def _timestamp(dt):
    ts = Timestamp()
    ts.FromDatetime(dt.astimezone(timezone.utc).replace(tzinfo=None))
    return ts


def job_to_proto(cj):
    job, c = cj.job, cj.classification
    msg = pb.ClassifiedJob(
        key=job.key,
        source=job.source,
        source_id=job.source_id,
        title=job.title or "",
        company=job.company or "",
        location=job.location or "",
        link=job.link or "",
        description=job.description or "",
        scraped_at=_timestamp(job.scraped_at),
        company_logo_url=job.company_logo_url or "",
        is_new=cj.is_new,
        cluster=c.cluster if c else "",
        confidence=c.confidence if c else 0.0,
        skills=list(c.skills) if c else [],
        duplicate_candidate_keys=cj.duplicate_candidate_keys,
        evidence=processing_evidence(c, job, cj.is_new),
    )
    if job.posted_at:
        msg.posted_at.CopyFrom(_timestamp(job.posted_at))
    return msg


def processing_evidence(classification, job=None, is_new=True):
    evidence = pb.ProcessingEvidence()
    if classification:
        evidence.relevance = classification.relevance
        evidence.rationale = classification.rationale
        evidence.secondary_cluster = classification.secondary_cluster
        evidence.scores.update(classification.scores)
        evidence.title_clusters.extend(classification.title_clusters)
        for item in classification.evidence:
            evidence.skills.add(skill_id=item.skill.id, name=item.skill.name, context=item.context,
                                broader_skill_ids=item.broader_skill_ids)
    if job:
        text = normalize(job.description or "")
        evidence.description_status = ("available" if text else "known_key_skip"
                                       if not is_new and job.source in {"linkedin", "itpro"} else "unavailable")
        if text:
            evidence.description_fingerprint = hashlib.sha256(text.encode("utf-8")).hexdigest()
        evidence.normalized_title = normalize(job.title or "")
        evidence.normalized_company = normalize(job.company or "")
        evidence.normalized_location = normalize(job.location or "")
    return evidence


def summary_to_proto(result):
    taxonomy = active()
    return pb.ScrapeSummary(
        total=len(result.jobs),
        new_jobs=result.new_count,
        counts=result.counts,
        errors=result.errors,
        job_index_status=result.job_index_status,
        diagnostics={name: pb.SourceDiagnostics(**data) for name, data in result.diagnostics.items()},
        taxonomy_version=taxonomy.version,
        taxonomy_fingerprint=taxonomy.fingerprint,
        classifier_version=CLASSIFIER_VERSION,
        extraction_version=EXTRACTION_VERSION,
    )


def job_to_json(cj):
    job, c = cj.job, cj.classification
    data = job.to_dict()
    data.update(
        key=job.key,
        posted_at=job.posted_at.isoformat() if job.posted_at else None,
        is_new=cj.is_new,
        cluster=c.cluster if c else None,
        confidence=c.confidence if c else None,
        skills=list(c.skills) if c else [],
    )
    return data
