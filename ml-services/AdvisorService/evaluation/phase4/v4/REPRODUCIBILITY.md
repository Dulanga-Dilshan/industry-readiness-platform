# V4 reproducibility

Restore the Phase 4 checkout and its original development evidence. For archive restoration, extract V1, V2 and V3 in order, then overlay V4. Store each historical archive in its original phase directory. The V4 archive embeds the byte-identical V3 archive, which embeds V2 and V1. The frozen V4 packet, rubric, validation plan and wire schema hashes live in `evaluator_manifest.json`. Keep held-out data reserved.

Use `.venv/Scripts/python.exe evaluation/phase4/quality_v4.py prepare --figures` to create or verify an offline checkpoint. Use `report --figures` to regenerate reports and the ZIP. Use the existing isolated Matplotlib setup. The offline `repair` stage can reconcile an interrupted write.

For an authorized provider run, set the free account's Groq key privately in the process environment. Invoke the same entry point with stage `smoke`, then `pilot`, then `confirmation`, then `full`, each with `--free-account-confirmed --interval 25 --figures`. Every subsequent stage has a gate. A daily quota interruption preserves the journals and original attempts. The runner honors the recorded cooldown. It never uses another provider or a different scoring protocol.

Genuine reviews use the protected blinded package and separate human analysis entry point. [Human-led protocol](HUMAN_LED_EVALUATION_FALLBACK_PLAN.md) · [Original plotting setup](../REPRODUCIBILITY.md)
