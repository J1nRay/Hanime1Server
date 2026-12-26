"""播放列表（自定义合集）API 测试。"""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import container
from app.db.database import Database
from app.main import app
from app.services.playlist_service import PlaylistService


@pytest.fixture
def client(tmp_path, monkeypatch):
    s = container.settings
    monkeypatch.setattr(s, "data_dir", tmp_path / "data")
    monkeypatch.setattr(s, "download_dir", tmp_path / "downloads")
    monkeypatch.setattr(s, "env_file", tmp_path / ".env")
    monkeypatch.setattr(s, "frontend_dist", tmp_path / "no_dist")
    monkeypatch.setattr(s, "access_password", "")
    container.video_service.clear_cache()
    with TestClient(app) as test_client:
        yield test_client
    container.video_service.clear_cache()


def _snapshot(video_id: str, title: str = "标题", cover: str = "") -> dict:
    return {
        "video_id": video_id,
        "title": title,
        "cover_url": cover or f"https://example.com/{video_id}.jpg",
        "duration": "22:00",
        "view_count": 100,
        "like_rate": "95%",
    }


def test_playlist_crud_flow(client):
    assert client.get("/api/playlists").json() == []

    # 创建校验
    assert client.post("/api/playlists", json={"name": ""}).status_code == 422
    assert client.post("/api/playlists", json={"name": "x" * 61}).status_code == 422
    assert client.post("/api/playlists", json={"name": "   "}).status_code == 400

    created = client.post("/api/playlists", json={"name": "  我的精选  ", "description": "周末看"}).json()
    pid = created["id"]
    assert created["name"] == "我的精选"
    assert created["description"] == "周末看"
    assert created["item_count"] == 0 and created["items"] == []

    # 按顺序加入条目
    assert client.post(f"/api/playlists/{pid}/items", json=_snapshot("2001", "第一部")).status_code == 200
    client.post(f"/api/playlists/{pid}/items", json=_snapshot("2002", "第二部"))
    detail = client.post(f"/api/playlists/{pid}/items", json=_snapshot("2003", "第三部")).json()
    assert detail["item_count"] == 3
    assert [(i["video_id"], i["position"]) for i in detail["items"]] == [
        ("2001", 0),
        ("2002", 1),
        ("2003", 2),
    ]

    # 重复加入：保持位置，仅刷新快照
    detail = client.post(
        f"/api/playlists/{pid}/items", json=_snapshot("2002", "第二部（更新）")
    ).json()
    assert detail["item_count"] == 3
    assert detail["items"][1]["title"] == "第二部（更新）"
    assert [i["position"] for i in detail["items"]] == [0, 1, 2]

    # 重排（忽略不存在的 ID 并去重）
    detail = client.put(
        f"/api/playlists/{pid}/order",
        json={"video_ids": ["2003", "2001", "9999", "2003", "2002"]},
    ).json()
    assert [i["video_id"] for i in detail["items"]] == ["2003", "2001", "2002"]
    assert [i["position"] for i in detail["items"]] == [0, 1, 2]

    # 移除中间项后位置重新连续
    detail = client.delete(f"/api/playlists/{pid}/items/2001").json()
    assert [(i["video_id"], i["position"]) for i in detail["items"]] == [("2003", 0), ("2002", 1)]

    # 修改名称与简介
    updated = client.put(f"/api/playlists/{pid}", json={"name": " 新名称 ", "description": "新的简介"}).json()
    assert updated["name"] == "新名称" and updated["description"] == "新的简介"
    assert updated["item_count"] == 2

    # 列表摘要：计数与封面（按顺序最多 4 张）
    summaries = client.get("/api/playlists").json()
    assert len(summaries) == 1
    assert summaries[0]["id"] == pid
    assert summaries[0]["item_count"] == 2
    assert summaries[0]["covers"] == [
        "https://example.com/2003.jpg",
        "https://example.com/2002.jpg",
    ]
    assert summaries[0]["items"] if "items" in summaries[0] else True

    # 非法视频 ID
    assert client.post(f"/api/playlists/{pid}/items", json=_snapshot("bad id!")).status_code == 400

    # 删除合集 → 详情 404、列表为空
    assert client.delete(f"/api/playlists/{pid}").json()["removed"] is True
    assert client.get(f"/api/playlists/{pid}").status_code == 404
    assert client.get("/api/playlists").json() == []


def test_playlist_not_found(client):
    assert client.get("/api/playlists/999").status_code == 404
    assert client.put("/api/playlists/999", json={"name": "x"}).status_code == 404
    assert client.delete("/api/playlists/999").status_code == 404
    assert client.post("/api/playlists/999/items", json=_snapshot("2001")).status_code == 404
    assert client.delete("/api/playlists/999/items/2001").status_code == 404
    assert client.put("/api/playlists/999/order", json={"video_ids": []}).status_code == 404


def test_playlist_empty_operations(client):
    pid = client.post("/api/playlists", json={"name": "空列表"}).json()["id"]
    assert client.put(f"/api/playlists/{pid}/order", json={"video_ids": []}).json()["items"] == []
    removed = client.delete(f"/api/playlists/{pid}/items/not-exist")
    assert removed.status_code == 200 and removed.json()["items"] == []
    # 不存在的合集不影响其它合集的隔离性
    pid2 = client.post("/api/playlists", json={"name": "另一个"}).json()["id"]
    client.post(f"/api/playlists/{pid2}/items", json=_snapshot("2001"))
    assert client.get(f"/api/playlists/{pid}").json()["item_count"] == 0
    assert client.get("/api/playlists").json()[0]["id"] == pid2


def test_playlist_items_carry_watch_progress(client):
    pid = client.post("/api/playlists", json={"name": "追剧列表"}).json()["id"]
    for vid in ("3001", "3002", "3003"):
        client.post(f"/api/playlists/{pid}/items", json=_snapshot(vid, f"第{vid}集"))

    # 无历史记录时默认 0 / False
    items = client.get(f"/api/playlists/{pid}").json()["items"]
    assert all(i["watch_position"] == 0 and i["watch_duration"] == 0 and i["watch_finished"] is False for i in items)

    # 观看部分进度
    client.put(
        "/api/library/history/3001",
        json={"title": "第3001集", "position": 125.5, "duration": 600, "finished": False},
    )
    # 看完（后端会把 position 归零并置 finished=True）
    client.put(
        "/api/library/history/3002",
        json={"title": "第3002集", "position": 598, "duration": 600, "finished": True},
    )

    detail = client.get(f"/api/playlists/{pid}").json()
    by_id = {i["video_id"]: i for i in detail["items"]}
    assert by_id["3001"]["watch_position"] == 125.5
    assert by_id["3001"]["watch_duration"] == 600
    assert by_id["3001"]["watch_finished"] is False
    assert by_id["3002"]["watch_finished"] is True
    assert by_id["3002"]["watch_position"] == 0
    assert by_id["3003"]["watch_finished"] is False

    # 快照字段（title/duration 文案）不受历史覆盖
    assert by_id["3001"]["title"] == "第3001集"
    assert by_id["3001"]["duration"] == "22:00"

    # 移除历史后合集条目恢复未看状态
    client.delete("/api/library/history/3002")
    by_id = {i["video_id"]: i for i in client.get(f"/api/playlists/{pid}").json()["items"]}
    assert by_id["3002"]["watch_finished"] is False and by_id["3002"]["watch_position"] == 0


def test_history_lookup_endpoint(client):
    # 空列表安全返回空数组
    assert client.post("/api/library/history/lookup", json={"video_ids": []}).json() == []

    # 超过 500 条拒绝
    assert client.post(
        "/api/library/history/lookup", json={"video_ids": [str(i) for i in range(501)]}
    ).status_code == 422

    client.put("/api/library/history/4001", json={"title": "A", "position": 30, "duration": 100})
    client.put("/api/library/history/4002", json={"title": "B", "position": 0, "duration": 100, "finished": True})
    client.put("/api/library/history/4999", json={"title": "不在查询里", "position": 10, "duration": 100})

    # 去重、忽略空白与未知 ID
    found = client.post(
        "/api/library/history/lookup",
        json={"video_ids": ["4002", "4001", "4001", "  ", "404404"]},
    ).json()
    by_id = {item["video_id"]: item for item in found}
    assert set(by_id.keys()) == {"4001", "4002"}
    assert by_id["4001"]["position"] == 30
    assert by_id["4001"]["duration_seconds"] == 100
    assert by_id["4002"]["finished"] is True


async def test_concurrent_adds_keep_positions_and_summary_query_bounded(tmp_path, monkeypatch):
    db = Database()
    await db.connect(tmp_path / "playlists.db")
    try:
        service = PlaylistService(db)
        pid = (await service.create("first"))["id"]
        await service.create("empty")
        await asyncio.gather(*(service.add_item(pid, _snapshot(str(i))) for i in range(6)))
        items = (await service.get_detail(pid))["items"]
        assert [item["position"] for item in items] == list(range(6))

        calls = 0
        fetchall = db.fetchall

        async def count(*args):
            nonlocal calls
            calls += 1
            return await fetchall(*args)

        monkeypatch.setattr(db, "fetchall", count)
        summaries = {row["id"]: row for row in await service.list_summaries()}
        assert calls == 1
        assert len(summaries) == 2
        assert summaries[pid]["covers"] == [item["cover_url"] for item in items[:4]]
    finally:
        await db.close()
