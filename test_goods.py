import json
from copy import deepcopy

import pytest
from fastapi import HTTPException

import goods
from store import new_world


@pytest.fixture()
def actors():
    d = new_world("default", "Town")
    d["items"] = {}
    d["world"]["locations"] = [dict(id="dock", name="Dock")]
    a = dict(id="a", name="Ada", inventory={}, location="")
    b = dict(id="b", name="Ben", inventory={}, location="")
    d["npcs"].update(a=a, b=b)
    return d, a, b


def kind(d, name="Coin", **props):
    record = goods.definition(dict(name=name, **props))
    d["world"]["objects"].append(record)
    return record["id"]


def create(d, k, holder="place:", **fields):
    return goods.create(d, dict(type=k, holder=holder, **fields))["id"]


def act(d, p, op, key="", **fields):
    return goods.act(d, p, dict(op=op, id=key, **fields))


def deny(d, p, op, key, **fields):
    original = deepcopy(d)
    with pytest.raises(HTTPException):
        act(d, p, op, key, **fields)
    assert d == original


def visible(d, p):
    return {item["id"] for item in goods.visible(d, p)}


def test_book_in_hidden_case(actors):
    d, a, b = actors
    case = kind(d, "Case", container=True)
    journal = kind(d, "Journal", writable=True)
    outer = create(d, case, visibility="hidden")
    inner = create(d, case, "item:" + outer, open=True)
    book = create(
        d, journal, "item:" + inner, visibility="hidden", text="Private writing"
    )
    assert not visible(d, a)
    deny(d, a, "search", inner)
    act(d, a, "search")
    assert visible(d, a) == {outer}
    act(d, a, "open", outer)
    assert visible(d, a) == {outer, inner}
    deny(d, a, "read", book)
    act(d, a, "search", inner)
    assert visible(d, a) == {outer, inner, book} and not visible(d, b)
    assert "Private writing" not in json.dumps(
        [goods.visible(d, a), goods.options(d, a)]
    )
    assert act(d, a, "read", book)["entries"][0]["text"] == "Private writing"
    deny(d, b, "read", book)
    act(d, a, "close", outer)
    deny(d, a, "read", book)
    deny(d, a, "retrieve", book)
    deny(d, a, "search", inner)


def test_private_owner_and_gifting(actors):
    d, a, b = actors
    k = kind(d, "Diary", writable=True, unique=True)
    diary = create(d, k, "person:a", visibility="private", title="Reflections")
    act(d, a, "write", diary, text="First")
    deny(d, a, "write", diary, text="Erase")
    deny(d, a, "append", diary, text=" ")
    act(d, a, "append", diary, text="Second", author="b")
    entries = act(d, a, "read", diary)["entries"]
    assert [row["author"] for row in entries] == ["a", "a"]
    assert [row["text"] for row in entries] == ["First", "Second"]
    deny(d, a, "withdraw", diary)
    act(d, a, "place", diary)
    act(d, b, "search")
    assert not visible(d, b)
    deny(d, b, "take", diary)
    act(d, a, "take", diary)
    b["location"] = "dock"
    deny(d, a, "give", diary, target="b")
    b["location"] = ""
    act(d, a, "give", diary, target="b")
    assert not visible(d, a) and visible(d, b) == {diary}
    assert act(d, b, "read", diary)["entries"] == entries
    with pytest.raises(HTTPException):
        create(d, k)


def test_legacy_stack_and_snapshot_revalidation(actors):
    d, a, b = actors
    d["world"]["objects"] = [dict(id="key", name="Key", description="Old type")]
    a["inventory"] = {"key": 2}
    key = act(d, a, "deposit", "key")["id"]
    assert a["inventory"]["key"] == 1
    assert "Old type" in act(d, b, "inspect", key)["message"]
    deny(d, b, "withdraw", key)
    deny(d, b, "take", key)
    act(d, a, "withdraw", key)
    assert a["inventory"]["key"] == 2
    deny(d, a, "withdraw", key)
    dropped = create(d, "key")
    act(d, b, "take", dropped)
    assert not visible(d, a)
    deny(d, a, "take", dropped)


def test_cycle_guards_and_nonempty_containers(actors):
    d, a, b = actors
    k = kind(d, "Box", container=True)
    outer = create(d, k, "person:a", open=True)
    inner = create(d, k, "person:a", open=True)
    act(d, a, "store", inner, target=outer)
    deny(d, a, "store", outer, target=inner)
    deny(d, a, "store", outer, target=outer)
    deny(d, a, "withdraw", outer)
    deny(d, a, "give", outer, target="b")
    act(d, a, "retrieve", inner)
    act(d, a, "give", outer, target="b")
    assert visible(d, a) == {inner} and visible(d, b) == {outer}


def test_no_theft_through_unowned_container(actors):
    d, a, b = actors
    box = create(d, kind(d, container=True), open=True)
    ring = create(d, kind(d, "Ring", tradeable=False), "person:a")
    act(d, a, "store", ring, target=box)
    deny(d, b, "retrieve", ring)
    deny(d, b, "take", box)
    deny(d, b, "withdraw", box)
    act(d, a, "retrieve", ring)
    deny(d, a, "give", ring, target="b")


def test_consumption_comfort_and_inaccessible_actions(actors):
    d, a, b = actors
    bed = create(d, kind(d, "Bed", portable=False, comfort=82))
    assert act(d, b, "use", bed)["comfort"] == 82
    deny(d, a, "take", bed)
    apple = create(d, kind(d, "Apple", consumable=True))
    deny(d, a, "use", apple)
    act(d, a, "take", apple)
    act(d, a, "use", apple)
    assert apple not in d["items"]
    deny(d, a, "use", apple)
    a["location"] = "dock"
    deny(d, a, "use", bed)


@pytest.mark.parametrize(
    "changes",
    [
        dict(holder="place:elsewhere"),
        dict(holder="item:no"),
        dict(holder="wrong"),
        dict(owner="nobody"),
        dict(holder="person:a", owner="b"),
        dict(open=True),
        dict(text="Not a book"),
        dict(visibility="private"),
        dict(type="bad"),
    ],
)
def test_bad_admin_placement(actors, changes):
    d, a, b = actors
    config = dict(type=kind(d), holder="place:")
    with pytest.raises(HTTPException):
        goods.create(d, {**config, **changes})
    assert not d["items"]


@pytest.mark.parametrize(
    "changes", [dict(name=" "), dict(comfort=101), dict(comfort=True), dict(portable=1)]
)
def test_bad_definition(changes):
    with pytest.raises(HTTPException):
        goods.definition({"name": "Good", **changes})
