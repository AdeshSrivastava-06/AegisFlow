from backend.app.config import settings
from scripts.run_demo import run_demo_story


def test_b3_e2e_demo_story_on_temp_db(client):
    summary = run_demo_story(
        base_url="http://testserver",
        admin_key=settings.DEMO_ADMIN_KEY,
        auto_approve=True,
        http_client=client,
    )
    assert summary["blocked_score"] >= 70
    assert summary["paused_refunded"] == 6500
    assert summary["emails_sent"] == 0
    assert summary["hash_restored"] is True
    assert summary["rollback_steps"] == ["verified_not_applied", "restored", "restored"]

    chain_res = client.get(
        f"/v1/chains/{summary['chain_id']}",
        headers={"X-API-Key": settings.DEMO_ADMIN_KEY},
    )
    assert chain_res.status_code == 200
    steps = chain_res.json()["steps"]
    assert [s["rollback_status"] for s in steps] == ["ROLLED_BACK", "ROLLED_BACK", "FAILED"]
    assert steps[2]["execution_status"] == "FAILED"
