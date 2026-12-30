"""Give the existing gameplay scenarios a separate authenticated cookie for each actor."""
from fastapi.testclient import TestClient
from accounts import COOKIE


class GameplayClient(TestClient):
    def __init__(self, app):
        super().__init__(app)
        self.players = {}

    def request(self, method, url, **kwargs):
        payload = kwargs.get("json") or kwargs.get("params") or {}
        name = payload.get("username") if isinstance(payload, dict) else None
        if not name or "/admin/" in url:
            return super().request(method, url, **kwargs)
        world = "/".join(url.split("/")[:5])
        key = world, name.casefold()
        if url.endswith("/users"):
            body = dict(username=name, password="scenario password")
            self.cookies.delete(COOKIE)
            if key not in self.players:
                res = super().request("POST", world+"/account/register", json=body)
                if not res.is_success:
                    return res
                pending = self.get(world+"/admin/state").json()["accounts"]["pending"]
                ident = next(x["id"] for x in pending if x["name"] == name)
                self.post(world+"/admin/accounts", json=dict(id=ident,action="approve")).raise_for_status()
            res = super().request("POST", world+"/account/login", json=body)
            res.raise_for_status()
            self.players[key] = self.cookies[COOKIE]
            return res
        if key in self.players:
            self.cookies.set(COOKIE,self.players[key],domain="testserver.local",path="/")
        return super().request(method,url,**kwargs)
