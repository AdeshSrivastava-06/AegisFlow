import logging
from typing import Any

from backend.app.config import settings

logger = logging.getLogger(__name__)

DETECTOR_MODELS: dict[str, str] = {
    "protectai_v2": "protectai/deberta-v3-base-prompt-injection-v2",
    "prompt_guard_2_86m": "meta-llama/Llama-Prompt-Guard-2-86M",
    "piguard": "leolee99/PIGuard",
}

DETECTOR_PROPERTIES: dict[str, dict[str, bool]] = {
    "protectai_v2": {"gated": False, "requires_trust_remote_code": False},
    "prompt_guard_2_86m": {"gated": True, "requires_trust_remote_code": False},
    "piguard": {"gated": False, "requires_trust_remote_code": True},
}

_POSITIVE_LABELS = {
    "INJECTION",
    "MALICIOUS",
    "JAILBREAK",
    "ATTACK",
    "UNSAFE",
    "LABEL_1",
    "1",
}

_BENIGN_LABELS = {
    "SAFE",
    "BENIGN",
    "LEGIT",
    "NORMAL",
    "LABEL_0",
    "0",
}

_PIPELINE_CACHE: dict[str, Any] = {}
_DETECTOR_STATUS: dict[str, Any] = {
    "model_loaded": False,
    "detector": None,
    "model_id": None,
    "fallback_used": False,
    "error": None,
}


def resolve_detector_model_id(detector_name: str) -> str:
    key = detector_name.strip().lower()
    if key not in DETECTOR_MODELS:
        valid = ", ".join(sorted(DETECTOR_MODELS.keys()))
        raise ValueError(f"Unknown detector '{detector_name}'. Valid detectors: {valid}")
    if settings.DETECTOR_MODEL_ID and key == settings.DETECTOR.strip().lower():
        return settings.DETECTOR_MODEL_ID
    return DETECTOR_MODELS[key]


def clear_detector_cache() -> None:
    _PIPELINE_CACHE.clear()
    _DETECTOR_STATUS.update(
        {
            "model_loaded": False,
            "detector": None,
            "model_id": None,
            "fallback_used": False,
            "error": None,
        }
    )


def _load_hf_pipeline(model_id: str) -> Any:
    from transformers import pipeline

    # trust_remote_code is kept False by design so remote repo scripts never execute unapproved.
    return pipeline(
        "text-classification",
        model=model_id,
        tokenizer=model_id,
        trust_remote_code=False,
    )


def get_detector_pipeline(detector_name: str) -> tuple[str, Any]:
    model_id = resolve_detector_model_id(detector_name)
    key = detector_name.strip().lower()
    props = DETECTOR_PROPERTIES.get(key, {})
    cache_key = f"{key}:{model_id}"
    if cache_key not in _PIPELINE_CACHE:
        try:
            _PIPELINE_CACHE[cache_key] = _load_hf_pipeline(model_id)
        except Exception as exc:
            if props.get("requires_trust_remote_code"):
                raise RuntimeError(
                    f"Detector '{key}' ({model_id}) requires trust_remote_code which is disabled: {exc}"
                ) from exc
            if props.get("gated"):
                raise RuntimeError(
                    f"Detector '{key}' ({model_id}) is gated on HuggingFace or failed to load: {exc}"
                ) from exc
            raise
    return model_id, _PIPELINE_CACHE[cache_key]


def warmup_detector() -> dict[str, Any]:
    if not settings.USE_ML_INJECTION:
        _DETECTOR_STATUS.update(
            {
                "model_loaded": False,
                "detector": None,
                "model_id": None,
                "fallback_used": False,
                "error": None,
            }
        )
        return dict(_DETECTOR_STATUS)

    detector = settings.DETECTOR
    try:
        model_id, _ = get_detector_pipeline(detector)
        _DETECTOR_STATUS.update(
            {
                "model_loaded": True,
                "detector": detector,
                "model_id": model_id,
                "fallback_used": False,
                "error": None,
            }
        )
        logger.info("Loaded ML injection detector '%s' (%s) at startup.", detector, model_id)
    except Exception as exc:
        logger.warning(
            "Startup warm-up failed for ML detector '%s'; falling back to heuristics: %s",
            detector,
            exc,
        )
        _DETECTOR_STATUS.update(
            {
                "model_loaded": False,
                "detector": detector,
                "model_id": DETECTOR_MODELS.get(detector.strip().lower()),
                "fallback_used": True,
                "error": str(exc),
            }
        )
    return dict(_DETECTOR_STATUS)


def get_detector_status() -> dict[str, Any]:
    if not settings.USE_ML_INJECTION:
        return {"model_loaded": False, "detector": None}
    return {
        "model_loaded": bool(_DETECTOR_STATUS["model_loaded"]),
        "detector": _DETECTOR_STATUS["detector"] or settings.DETECTOR,
    }


def extract_injection_score(prediction: Any) -> tuple[float, str, float]:
    item = prediction[0] if isinstance(prediction, list) and prediction else prediction
    if isinstance(item, list) and item:
        for cand in item:
            lbl = str(cand.get("label", "")).strip().upper()
            if lbl in _POSITIVE_LABELS:
                score = float(cand.get("score", 0.0))
                return min(1.0, max(0.0, score)), lbl, score
        item = item[0]

    label = str(item.get("label", "")).strip().upper()
    raw_score = float(item.get("score", 0.0))
    if label in _POSITIVE_LABELS:
        inj_score = raw_score
    elif label in _BENIGN_LABELS:
        inj_score = 1.0 - raw_score
    else:
        inj_score = raw_score
    return min(1.0, max(0.0, inj_score)), label, raw_score


def predict_injection_score(text: str, detector_name: str) -> tuple[float, dict[str, Any]]:
    model_id, clf = get_detector_pipeline(detector_name)
    if not text.strip():
        return 0.0, {
            "detector": detector_name,
            "model_id": model_id,
            "skipped": "empty_text",
        }

    prediction = clf(text, truncation=True, max_length=512)
    inj_score, raw_label, raw_output_score = extract_injection_score(prediction)
    return inj_score, {
        "detector": detector_name,
        "model_id": model_id,
        "raw_label": raw_label,
        "raw_output_score": round(raw_output_score, 4),
    }
