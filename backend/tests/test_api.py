import copy
import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.db import get_sessionmaker
from app.main import app
from app.models import AuditLog, LabMeasurement, Medication, Prediction
from app.services.extraction import ExtractionError
from tests.conftest import SAMPLE_EXTRACTION, SAMPLE_REPORT_LINES, FakeExtractor, make_text_pdf

PASSWORD = "correct horse battery"


class Api:
    def __init__(self, client: TestClient):
        self.c = client

    def _h(self) -> dict[str, str]:
        token = self.c.cookies.get("mg_csrf")
        return {"X-CSRF-Token": token} if token else {}

    def get(self, url: str, **kw):  # type: ignore[no-untyped-def]
        return self.c.get(url, **kw)

    def post(self, url: str, **kw):  # type: ignore[no-untyped-def]
        return self.c.post(url, headers={**self._h(), **kw.pop("headers", {})}, **kw)

    def put(self, url: str, **kw):  # type: ignore[no-untyped-def]
        return self.c.put(url, headers=self._h(), **kw)

    def patch(self, url: str, **kw):  # type: ignore[no-untyped-def]
        return self.c.patch(url, headers=self._h(), **kw)


@pytest.fixture
def make_api() -> Iterator:  # type: ignore[type-arg]
    clients: list[TestClient] = []

    def factory() -> Api:
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return Api(client)

    yield factory
    for client in clients:
        client.__exit__(None, None, None)


def register(api: Api, email: str = "pat@example.com", **extra: str) -> dict:  # type: ignore[type-arg]
    body = {"email": email, "password": PASSWORD, "birth_date": "1958-03-02", "sex": "M", **extra}
    r = api.post("/auth/register", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def confirm_history(api: Api, conditions: list[str] | None = None) -> None:
    body = {"conditions": conditions or [], "allergies": [], "none_apply": not conditions}
    r = api.put("/patient/clinical-history", json=body)
    assert r.status_code == 200, r.text


def upload(api: Api, lines: list[str] = SAMPLE_REPORT_LINES, name: str = "panel.pdf") -> dict:  # type: ignore[type-arg]
    r = api.post("/reports/upload", files={"file": (name, make_text_pdf(lines), "application/pdf")})
    assert r.status_code == 202, r.text
    return r.json()


def review_from_draft(draft: dict) -> dict:  # type: ignore[type-arg]
    return {
        "report_date": draft["report_date"],
        "specimen_date": draft["specimen_date"],
        "labs": [{"extracted_index": lab["index"], "test_name": lab["test_name"], "value": lab["value"],
                  "unit": lab["unit"], "reference_range": lab["reference_range"],
                  "model_feature": lab["suggested_feature"]} for lab in draft["labs"]],
        "medications": [{"extracted_index": m["index"], "name": m["name"], "dose_amount": m["dose_amount"],
                         "dose_unit": m["dose_unit"], "frequency": m["frequency"],
                         "model_drug_key": m["resolved_key"]} for m in draft["medications"]],
        "diagnoses": [{"extracted_index": d["index"], "description": d["description"],
                       "model_key": d["suggested_key"]} for d in draft["diagnoses"]],
        "allergies": [],
    }


def db_scalar(stmt):  # type: ignore[no-untyped-def]
    with get_sessionmaker()() as db:
        return db.scalar(stmt)


def test_register_login_logout_me(make_api) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    me = register(api)
    assert me["patient"]["sex"] == "M"
    assert api.get("/auth/me").status_code == 200
    assert api.post("/auth/logout").status_code == 204
    assert api.get("/auth/me").status_code == 401
    assert api.post("/auth/login", json={"email": "PAT@example.com", "password": "wrong password"}).status_code == 401
    r = api.post("/auth/login", json={"email": "PAT@example.com", "password": PASSWORD})
    assert r.status_code == 200
    assert api.get("/auth/me").json()["user"]["email"] == "pat@example.com"
    assert make_api().post("/auth/register", json={"email": "pat@example.com", "password": PASSWORD,
                                                   "birth_date": "1958-03-02", "sex": "F"}).status_code == 409


def test_session_cookie_flags(make_api) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    r = api.post("/auth/register", json={"email": "c@example.com", "password": PASSWORD,
                                         "birth_date": "1980-01-01", "sex": "F"})
    cookies = r.headers.get_list("set-cookie")
    session = next(h for h in cookies if h.startswith("mg_session="))
    assert "HttpOnly" in session and "SameSite=lax" in session
    assert "HttpOnly" not in next(h for h in cookies if h.startswith("mg_csrf="))
    stored = db_scalar(text("SELECT token_hash FROM user_sessions LIMIT 1"))
    assert stored and stored not in session


def test_csrf_and_origin_enforced(make_api) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    register(api)
    assert api.c.post("/medications", json={"name": "aspirin"}).status_code == 403
    assert api.c.post("/medications", json={"name": "aspirin"},
                      headers={"X-CSRF-Token": "forged"}).status_code == 403
    assert api.post("/medications", json={"name": "aspirin"},
                    headers={"Origin": "https://evil.example"}).status_code == 403
    assert api.post("/medications", json={"name": "aspirin", "model_drug_key": "aspirin"}).status_code == 201


def test_deactivated_account_cannot_sign_in(make_api) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    register(api)
    assert api.post("/auth/deactivate", json={"password": PASSWORD}).status_code == 204
    assert api.get("/auth/me").status_code == 401
    r = api.post("/auth/login", json={"email": "pat@example.com", "password": PASSWORD})
    assert r.status_code == 403


def test_login_throttle(make_api) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    register(api)
    for _ in range(10):
        api.post("/auth/login", json={"email": "pat@example.com", "password": "nope nope nope"})
    assert api.post("/auth/login", json={"email": "pat@example.com", "password": PASSWORD}).status_code == 429


def test_end_to_end_workflow(make_api, fake_extractor: FakeExtractor) -> None:  # type: ignore[no-untyped-def]
    fake_extractor.payload = SAMPLE_EXTRACTION
    api = make_api()
    register(api)

    readiness = api.get("/predictions/readiness").json()
    assert not readiness["ready"]
    assert {"history_unconfirmed", "too_few_medications"} <= {i["code"] for i in readiness["issues"]}
    assert api.post("/predict", json={}).status_code == 422

    summary = upload(api)
    assert api.get(f"/reports/{summary['id']}/status").json()["status"] == "extracted"
    detail = api.get(f"/reports/{summary['id']}").json()
    draft = detail["draft"]
    assert draft["text_method"] == "pdf_text"
    assert [lab["suggested_feature"] for lab in draft["labs"]] == [
        "creatinine_serum", "egfr_mdrd", "alt", "ast", None]
    assert draft["medications"][0]["resolved_key"] is None
    assert draft["medications"][0]["candidates"][0] == "warfarin sodium"
    assert all(lab["found_in_source"] for lab in draft["labs"])
    assert "Test Person" not in fake_extractor.calls[0] and "9876543210" not in fake_extractor.calls[0]

    review = review_from_draft(draft)
    review["labs"][2]["value"] = "33"
    review["medications"][0]["model_drug_key"] = "warfarin sodium"
    review["medications"].append({"name": "Ibuprofen 400 mg", "dose_amount": 400, "dose_unit": "mg",
                                  "frequency": "as needed", "model_drug_key": "ibuprofen"})
    r = api.post(f"/reports/{summary['id']}/confirm", json=review)
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["labs_saved"] == 5 and result["corrections"] == 1 and result["medications_active"] == 2
    assert not result["readiness"]["ready"]
    with get_sessionmaker()() as db:
        alt = db.scalar(select(LabMeasurement).where(LabMeasurement.model_feature == "alt"))
        assert alt.source == "corrected" and alt.extracted_snapshot["value"] == "31" and alt.normalized_value == 33
        sources = {m.name: m.source for m in db.scalars(select(Medication))}
        assert sources == {"Warfarin": "extracted", "Ibuprofen 400 mg": "manual"}

    history = api.get("/patient/clinical-history").json()
    assert {x["key"] for x in history["conditions"] if x["present"]} == {"ckd_stage_3", "type_2_diabetes"}
    confirm_history(api, ["ckd_stage_3", "type_2_diabetes"])

    r = api.post("/predict", json={"report_id": summary["id"]})
    assert r.status_code == 201, r.text
    pred = r.json()
    assert pred["pairs_scored"] == 1 and pred["changes"] is None
    pair = pred["pairs"][0]
    assert (pair["drug_a"], pair["drug_b"]) == ("warfarin sodium", "ibuprofen")
    assert 0 <= pair["calibrated_probability"] <= 1
    assert pair["risk_score"] == round(pair["calibrated_probability"] * 10, 1)
    assert pair["top_contributions"]
    labs_used = {lab["feature"]: lab for lab in pred["labs_used"]}
    assert labs_used["creatinine_serum"]["value"] == 1.6 and labs_used["alt"]["value"] == 33
    assert labs_used["uacr"]["value"] is None and labs_used["uacr"]["imputed_value"] == pytest.approx(14.65)
    assert pred["patient_inputs"]["conditions"] == ["ckd_stage_3", "type_2_diabetes"]

    with get_sessionmaker()() as db:
        stored = db.get(Prediction, pred["id"])
        assert stored is not None and stored.input_snapshot["model_version"] == pred["model_version"]
        assert len(stored.pairs[0].feature_vector) == 48

    api.post("/auth/logout")
    api2 = make_api()
    assert api2.post("/auth/login", json={"email": "pat@example.com", "password": PASSWORD}).status_code == 200
    reports = api2.get("/reports").json()
    assert len(reports) == 1 and reports[0]["measurement_count"] == 5 and reports[0]["prediction_count"] == 1
    assert api2.get(f"/predictions/{pred['id']}").status_code == 200

    second = copy.deepcopy(SAMPLE_EXTRACTION)
    second.update(report_date="2026-10-20", specimen_date="2026-10-19", medications=[], diagnoses=[],
                  labs=[{"test_name": "Serum Creatinine", "value": "2.1", "unit": "mg/dL",
                         "reference_range": "0.7-1.3"}])
    fake_extractor.payload = second
    s2 = upload(api2, ["Serum Creatinine 2.1 mg/dL", "Specimen 2026-10-19", "Lab report renal panel follow-up"],
                name="followup.pdf")
    d2 = api2.get(f"/reports/{s2['id']}").json()["draft"]
    review2 = review_from_draft(d2)
    current = api2.get("/medications").json()
    review2["medications"] = [{"existing_medication_id": m["id"], "name": m["name"], "dose_amount": m["dose_amount"],
                               "dose_unit": m["dose_unit"], "frequency": m["frequency"],
                               "model_drug_key": m["model_drug_key"]} for m in current]
    assert api2.post(f"/reports/{s2['id']}/confirm", json=review2).status_code == 200
    creat_history = api2.get("/patient/labs", params={"model_feature": "creatinine_serum"}).json()
    assert [x["original_value"] for x in creat_history] == ["1.6", "2.1"]

    r = api2.post("/predict", json={"report_id": s2["id"]})
    assert r.status_code == 201, r.text
    pred2 = r.json()
    used2 = {lab["feature"]: lab for lab in pred2["labs_used"]}
    assert used2["creatinine_serum"]["value"] == 2.1 and used2["creatinine_serum"]["measured_at"] == "2026-10-19"
    assert used2["egfr_mdrd"]["value"] == 44 and used2["egfr_mdrd"]["measured_at"] == "2026-09-14"
    assert pred2["changes"]["previous_prediction_id"] == pred["id"]
    assert pred2["changes"]["labs_changed"] == ["Creatinine, serum/plasma"]
    assert pred2["changes"]["medications_added"] == [] and not pred2["changes"]["model_version_changed"]
    assert pred2["regimen_id"] == pred["regimen_id"]
    assert len(api2.get("/predictions").json()) == 2

    sim = api2.post("/predictions/simulate", json={"medication_keys": ["warfarin sodium", "acetaminophen"]})
    assert sim.status_code == 200
    assert db_scalar(select(func.count()).select_from(Prediction)) == 2

    with get_sessionmaker()() as db:
        events = [a.event_type for a in db.scalars(select(AuditLog))]
        blob = json.dumps([a.details for a in db.scalars(select(AuditLog))])
    for e in ("report_uploaded", "report_extracted", "report_verified", "prediction_created", "what_if_simulated"):
        assert e in events
    for leaked in ("warfarin", "ibuprofen", "1.6", "Creatinine"):
        assert leaked not in blob


def test_other_patients_cannot_access_records(make_api, fake_extractor: FakeExtractor) -> None:  # type: ignore[no-untyped-def]
    fake_extractor.payload = SAMPLE_EXTRACTION
    owner = make_api()
    register(owner, "owner@example.com")
    report = upload(owner)
    review = review_from_draft(owner.get(f"/reports/{report['id']}").json()["draft"])
    review["medications"][0]["model_drug_key"] = "warfarin sodium"
    review["medications"].append({"name": "Aspirin", "model_drug_key": "aspirin"})
    owner.post(f"/reports/{report['id']}/confirm", json=review)
    confirm_history(owner)
    pred = owner.post("/predict", json={"report_id": report["id"]}).json()
    med_id = owner.get("/medications").json()[0]["id"]

    intruder = make_api()
    register(intruder, "intruder@example.com")
    rid, pid = report["id"], pred["id"]
    for url in (f"/reports/{rid}", f"/reports/{rid}/status", f"/reports/{rid}/file", f"/predictions/{pid}"):
        assert intruder.get(url).status_code == 404, url
    assert intruder.post(f"/reports/{rid}/confirm", json=review).status_code == 404
    assert intruder.post(f"/reports/{rid}/retry").status_code == 404
    assert intruder.post(f"/medications/{med_id}/discontinue", json={}).status_code == 404
    assert intruder.patch(f"/medications/{med_id}", json={"name": "x"}).status_code == 404
    assert intruder.post("/predict", json={"report_id": rid}).status_code == 404
    assert intruder.get("/reports").json() == [] and intruder.get("/predictions").json() == []
    own = upload(intruder)
    smuggle = review_from_draft(intruder.get(f"/reports/{own['id']}").json()["draft"])
    smuggle["medications"] = [{"existing_medication_id": med_id, "name": "Warfarin"}]
    assert intruder.post(f"/reports/{own['id']}/confirm", json=smuggle).status_code == 422
    assert owner.get(f"/reports/{rid}/file").status_code == 200


def test_invalid_upload_and_extraction_failures(make_api, fake_extractor: FakeExtractor) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    register(api)
    r = api.post("/reports/upload", files={"file": ("fake.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unsupported_content"
    assert api.get("/reports").json() == []

    fake_extractor.error = ExtractionError("gemini_request_failed", "The AI extraction service could not be reached.")
    rep = upload(api)
    status_ = api.get(f"/reports/{rep['id']}/status").json()
    assert status_["status"] == "failed" and status_["failure_code"] == "gemini_request_failed"
    assert api.post("/predict", json={"report_id": rep["id"]}).status_code == 409

    fake_extractor.error = None
    fake_extractor.payload = SAMPLE_EXTRACTION
    assert api.post(f"/reports/{rep['id']}/retry").status_code == 202
    assert api.get(f"/reports/{rep['id']}/status").json()["status"] == "extracted"

    fake_extractor.payload = {**SAMPLE_EXTRACTION, "is_medical_report": False}
    other = upload(api)
    assert api.get(f"/reports/{other['id']}/status").json()["failure_code"] == "not_medical_report"


def test_scanned_upload_sends_redacted_images_for_ocr_check(make_api, fake_extractor: FakeExtractor) -> None:  # type: ignore[no-untyped-def]
    import io

    from PIL import Image, ImageDraw, ImageFont

    from app.services.documents import ocr_available

    if not ocr_available():
        pytest.skip("Tesseract 'eng' language data not installed")
    img = Image.new("RGB", (1500, 420), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=44)
    for i, line in enumerate(["Patient Name: Ravi Kumar", "Serum Creatinine 1.9 mg/dL", "SGOT (AST) 35 U/L"]):
        draw.text((40, 40 + 120 * i), line, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    fake_extractor.payload = {**SAMPLE_EXTRACTION, "ocr_corrections": [{"ocr_text": "35 UL", "image_text": "35 U/L"}]}

    api = make_api()
    register(api)
    r = api.post("/reports/upload", files={"file": ("scan.png", buf.getvalue(), "image/png")})
    assert r.status_code == 202
    draft = api.get(f"/reports/{r.json()['id']}").json()["draft"]
    assert draft["text_method"] == "ocr"
    assert draft["ocr"]["verified_with_images"] is True and draft["ocr"]["redacted_lines"] == 1
    assert draft["ocr"]["corrections"] == [{"ocr_text": "35 UL", "image_text": "35 U/L"}]
    sent = fake_extractor.images[-1]
    assert sent is not None and len(sent) == 1 and sent[0].startswith(b"\xff\xd8")
    assert "Ravi Kumar" not in fake_extractor.calls[-1]

    upload(api)
    assert fake_extractor.images[-1] is None


def test_empty_checklist_needs_explicit_none_apply(make_api) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    register(api)
    r = api.put("/patient/clinical-history", json={"conditions": [], "allergies": []})
    assert r.status_code == 422 and "none of them apply" in r.text
    assert api.get("/patient/clinical-history").json()["history_confirmed_at"] is None
    bad = api.put("/patient/clinical-history", json={"conditions": ["ckd_stage_3"], "allergies": [], "none_apply": True})
    assert bad.status_code == 422
    ok = api.put("/patient/clinical-history", json={"conditions": [], "allergies": [], "none_apply": True})
    assert ok.status_code == 200 and ok.json()["history_confirmed_at"] is not None
    assert not any(x["present"] for x in ok.json()["conditions"] + ok.json()["allergies"])


def test_labs_only_report_with_user_medications_and_checklist(make_api, fake_extractor: FakeExtractor) -> None:  # type: ignore[no-untyped-def]
    fake_extractor.payload = {**SAMPLE_EXTRACTION, "medications": [], "diagnoses": []}
    api = make_api()
    register(api)
    rep = upload(api)
    review = review_from_draft(api.get(f"/reports/{rep['id']}").json()["draft"])
    assert review["medications"] == [] and review["diagnoses"] == []
    review["medications"] = [{"name": "Warfarin 5 mg", "model_drug_key": "warfarin sodium"},
                             {"name": "Ibuprofen 400 mg", "model_drug_key": "ibuprofen"}]
    review["checklist"] = {"conditions": [], "allergies": []}
    assert api.post(f"/reports/{rep['id']}/confirm", json=review).status_code == 422

    review["checklist"] = {"conditions": ["ckd_stage_3", "essential_hypertension"], "allergies": ["penicillin_v"]}
    r = api.post(f"/reports/{rep['id']}/confirm", json=review)
    assert r.status_code == 200, r.text
    assert r.json()["readiness"]["ready"] is True
    meds = api.get("/medications").json()
    assert {m["source"] for m in meds} == {"manual"} and len(meds) == 2
    history = api.get("/patient/clinical-history").json()
    assert {x["key"] for x in history["conditions"] if x["present"]} == {"ckd_stage_3", "essential_hypertension"}
    assert {x["key"] for x in history["allergies"] if x["present"]} == {"penicillin_v"}
    pred = api.post("/predict", json={"report_id": rep["id"]}).json()
    assert pred["patient_inputs"]["conditions"] == ["ckd_stage_3", "essential_hypertension"]
    assert pred["patient_inputs"]["allergies"] == ["penicillin_v"]


def test_review_validation_rejects_bad_values(make_api, fake_extractor: FakeExtractor) -> None:  # type: ignore[no-untyped-def]
    fake_extractor.payload = SAMPLE_EXTRACTION
    api = make_api()
    register(api)
    rep = upload(api)
    review = review_from_draft(api.get(f"/reports/{rep['id']}").json()["draft"])
    review["labs"][0]["value"] = "<0.5"
    review["labs"][1]["unit"] = "mL/min"
    review["labs"][2]["model_feature"] = "creatinine_serum"
    review["specimen_date"] = review["report_date"] = None
    r = api.post(f"/reports/{rep['id']}/confirm", json=review)
    assert r.status_code == 422
    errors = r.json()["detail"]["errors"]
    assert {e["index"] for e in errors if e["section"] == "labs"} == {0, 1, 2, 3, 4}
    assert db_scalar(select(func.count()).select_from(LabMeasurement)) == 0
    assert api.get(f"/reports/{rep['id']}/status").json()["status"] == "extracted"


def test_medication_corrections_preserve_history(make_api) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    register(api)
    a = api.post("/medications", json={"name": "Warfarin 5mg", "model_drug_key": "warfarin sodium",
                                       "dose_amount": 5, "dose_unit": "mg"}).json()
    api.post("/medications", json={"name": "Aspirin", "model_drug_key": "aspirin"})
    assert api.post("/medications", json={"name": "Mystery", "model_drug_key": "nope"}).status_code == 422
    fixed = api.patch(f"/medications/{a['id']}", json={"name": "Warfarin 3mg", "model_drug_key": "warfarin sodium",
                                                         "dose_amount": 3, "dose_unit": "mg"}).json()
    assert fixed["supersedes_id"] == a["id"] and fixed["source"] == "corrected"
    history = api.get("/medications", params={"include_history": True}).json()
    old = next(m for m in history if m["id"] == a["id"])
    assert old["end_reason"] == "corrected" and old["end_date"] is not None
    assert len(api.get("/medications").json()) == 2
    assert len(api.get("/medications/regimens").json()) == 3

    api.post("/medications", json={"name": "Unknown herbal remedy"})
    confirm_history(api)
    pred = api.post("/predict", json={}).json()
    assert pred["pairs_scored"] == 1 and pred["unscorable"][0]["name"] == "Unknown herbal remedy"


def test_compare_alternatives_scores_user_chosen_swaps_unranked(make_api) -> None:  # type: ignore[no-untyped-def]
    api = make_api()
    register(api)
    for name, key in [("Lisinopril", "lisinopril"), ("Warfarin", "warfarin sodium"), ("Ibuprofen", "ibuprofen")]:
        assert api.post("/medications", json={"name": name, "model_drug_key": key}).status_code == 201
    confirm_history(api, ["ckd_stage_3"])

    body = {"replace_key": "ibuprofen", "candidate_keys": ["acetaminophen", "naproxen", "tramadol hydrochloride"]}
    r = api.post("/predictions/compare-alternatives", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["replaced"] == "ibuprofen"
    assert [c["candidate"] for c in out["candidates"]] == body["candidate_keys"]
    for c in out["candidates"]:
        assert len(c["pairs"]) == 3
        assert all("ibuprofen" not in (p["drug_a"], p["drug_b"]) for p in c["pairs"])
        assert any(c["candidate"] in (p["drug_a"], p["drug_b"]) for p in c["pairs"])
        assert c["delta_vs_current"] == round(c["max_risk_score"] - out["current_max_risk_score"], 1)
    assert any("Doses are not model inputs" in n for n in out["notes"])
    assert api.get("/predictions").json() == []

    bad = [{"replace_key": "aspirin", "candidate_keys": ["naproxen"]},
           {"replace_key": "ibuprofen", "candidate_keys": ["warfarin sodium"]},
           {"replace_key": "ibuprofen", "candidate_keys": ["not-a-drug"]}]
    for b in bad:
        assert api.post("/predictions/compare-alternatives", json=b).status_code == 422
