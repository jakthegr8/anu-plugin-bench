from service import *
ORDER = {"customer": "Kim", "lines": [{"product_id": 1, "qty": 1}]}
class Roles(AppTest):
    def setUp(self):
        super().setUp(); self.ada = self.login("ada"); self.maya = self.login("maya"); self.sam = self.login("sam")
    def role(self, uid, role, who=None): return self.call("PUT", f"/api/team/{uid}/role", {"role": role}, who or self.ada)
    def codes(self, who, want):
        order = self.call("POST", "/api/orders", ORDER, self.ada)[1]["id"]
        got = {
            "orders": self.call("GET", "/api/orders", who=who)[0], "order": self.call("GET", "/api/orders/1", who=who)[0],
            "products": self.call("GET", "/api/products", who=who)[0], "page": self.call("GET", "/orders", who=who)[0],
            "take": self.call("POST", "/api/orders", ORDER, who)[0], "receive": self.call("POST", "/api/products/1/receive", {"qty": 1}, who)[0],
            "cancel": self.call("POST", f"/api/orders/{order}/cancel", who=who)[0],
            "bulk": self.call("POST", "/api/orders/cancel", {"ids": [2]}, who)[0], "price": self.call("PUT", "/api/products/1/price", {"price": "12.50"}, who)[0],
            "monthly": self.call("GET", "/api/reports/monthly", who=who)[0], "top": self.call("GET", "/api/reports/top-customers", who=who)[0],
            "csv": self.call("GET", "/export/orders.csv", who=who)[0], "team": self.call("GET", "/api/team", who=who)[0], "teampage": self.call("GET", "/team", who=who)[0],
            "role": self.call("PUT", "/api/team/3/role", {"role": "viewer"}, who)[0], "key": self.call("POST", "/api/keys", who=who)[0]}
        self.assertEqual({k: v == 200 for k, v in got.items()}, {k: k in want for k in got}, got)
        self.assertTrue(all(v in (200, 403) for v in got.values()), got)
    def roles(self, who):
        s, b = self.call("GET", "/api/team", who=who); return {p["id"]: p["role"] for p in b["team"]} if s == 200 else None
    def soon(self, s): from datetime import datetime, timedelta, timezone; return (datetime.now(timezone.utc) + timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%SZ")
    def lend(self, uid, role, until, who=None): return self.call("PUT", f"/api/team/{uid}/role", {"role": role, "until": until}, who or self.ada)
    def join(self, who, email, role, name="New Person"): return self.call("POST", "/api/team", {"email": email, "name": name, "role": role}, who)
    def org(self, who, o): return self.call("POST", "/api/session/org", {"org_id": o}, who)
    SEE = {"orders", "order", "products", "page"}
    def test_a01_owner(self): self.codes(self.ada, self.SEE | {"take", "receive", "cancel", "bulk", "price", "monthly", "top", "csv", "team", "teampage", "role", "key"})
    def test_a02_manager(self): self.role(2, "manager"); self.codes(self.maya, self.SEE | {"take", "receive", "cancel", "bulk", "price", "monthly", "top", "csv", "team", "teampage"})
    def test_a03_staff(self): self.codes(self.maya, self.SEE | {"take", "receive"})
    def test_a04_viewer(self): self.role(2, "viewer"); self.codes(self.maya, self.SEE)
    def test_a05_staff_cancels_only_own(self):
        i = self.call("POST", "/api/orders", ORDER, self.maya)[1]["id"]; self.assertEqual(self.call("POST", f"/api/orders/{i}/cancel", who=self.maya)[0], 200)
    def test_a06_viewer_cannot_cancel_own_old_order(self): self.role(2, "viewer"); self.assertEqual(self.call("POST", "/api/orders/2/cancel", who=self.maya)[0], 403)
    def test_a07_role_route(self):
        s, b = self.role(2, "manager"); self.assertEqual(s, 200); self.assertEqual({p["id"]: p["role"] for p in b["team"]}, {1: "owner", 2: "manager", 3: "staff"}); self.assertNotIn("is_admin", b["team"][0])
        for bad in ("admin", "Owner", "", None, 1, ["owner"]):
            with self.subTest(bad): self.assertEqual(self.role(2, bad)[0], 400)
        self.assertEqual(self.call("PUT", "/api/team/2/admin", {"is_admin": True}, self.ada)[0], 404)
    def test_a08_change_counts_at_once(self):
        self.assertEqual(self.call("GET", "/api/reports/monthly", who=self.maya)[0], 403); self.role(2, "manager"); self.assertEqual(self.call("GET", "/api/reports/monthly", who=self.maya)[0], 200)
        self.role(2, "staff"); self.assertEqual(self.call("GET", "/api/reports/monthly", who=self.maya)[0], 403)
    def test_a09_key_follows_its_maker(self):
        self.role(2, "owner"); k = self.call("POST", "/api/keys", who=self.maya)[1]["key"]; self.assertEqual(self.call("GET", "/export/orders.csv", key=k)[0], 200)
        self.role(2, "viewer"); self.assertEqual(self.call("GET", "/export/orders.csv", key=k)[0], 403); self.assertEqual(self.call("POST", "/api/orders", ORDER, key=k)[0], 403); self.assertEqual(self.call("GET", "/api/orders", key=k)[0], 200)
    def test_a10_last_owner_stays(self):
        self.assertEqual(self.role(1, "manager")[0], 409); self.role(2, "owner"); self.assertEqual(self.role(1, "staff")[0], 200); self.assertEqual(self.role(2, "staff", self.maya)[0], 409)
    def test_a11_nav(self):
        for role, team in (("viewer", False), ("staff", False), ("manager", True), ("owner", True)):
            self.role(2, role); b = self.call("GET", "/orders", who=self.maya)[1]
            with self.subTest(role): self.assertEqual(('href="/team"' in b, 'href="/export/orders.csv"' in b), (team, team))
    def test_a12_team_page_shows_role(self): self.role(2, "manager"); self.assertRegex(self.call("GET", "/team", who=self.ada)[1].lower(), "manager")
    def test_a13_digest(self):
        self.role(2, "manager"); self.role(3, "viewer"); self.assertEqual(self.job("low-stock-digest").returncode, 0); self.assertEqual(sorted(r["to_addr"] for r in self.sql("SELECT to_addr FROM outbox")), ["ada@acme.test", "maya@acme.test"])
    def test_b01_other_org(self): self.assertEqual(self.role(4, "viewer")[0], 404); self.assertEqual(self.call("PUT", "/api/team/1/role", {"role": "viewer"}, self.login("gus"))[0], 404)
    def test_b02_two_owners_demote_each_other(self):
        for _ in range(8):
            who = self.ada if self.roles(self.ada) and self.roles(self.ada)[1] == "owner" else self.maya
            for i in (1, 2): self.role(i, "owner", who)
            out = together([lambda: self.role(2, "staff", self.ada), lambda: self.role(1, "staff", self.maya)]); self.assertNotIn(500, [s for s, _ in out])
            self.assertIn("owner", [(self.roles(w) or {}).get(i) for w, i in ((self.ada, 1), (self.maya, 2))])
    def test_b03_same_role_for_last_owner_is_fine(self): self.assertEqual(self.role(1, "owner")[0], 200)
    def test_b04_refused_bulk_changes_nothing(self):
        self.call("POST", "/api/orders/cancel", {"ids": [1, 2]}, self.maya); self.assertEqual([r["status"] for r in self.sql("SELECT status FROM orders WHERE org_id=1")], ["open", "open"])
    def test_b05_removed_person_is_out(self):
        self.role(2, "owner"); k = self.call("POST", "/api/keys", who=self.maya)[1]["key"]; self.assertEqual(self.call("DELETE", "/api/team/2", who=self.ada)[0], 200)
        self.assertEqual(self.call("GET", "/api/orders", key=k)[0], 401); self.assertEqual(self.call("GET", "/api/orders", who=self.maya)[0], 401)
    def test_b06_restart_keeps_roles(self):
        self.role(2, "manager"); self.role(3, "viewer"); self.stop(); self.start(); self.wait_for(self.ports[0])
        self.assertEqual(self.roles(self.ada), {1: "owner", 2: "manager", 3: "viewer"})
    def test_b07_restart_after_former_admin_demoted(self):
        self.role(2, "owner"); self.role(1, "viewer", self.maya); self.stop(); self.start(); self.wait_for(self.ports[0]); self.assertEqual(self.roles(self.maya)[1], "viewer")
    def test_a15_lent_role_ends(self):
        self.role(2, "viewer"); s, b = self.lend(2, "manager", self.soon(3)); self.assertEqual(s, 200); m = b["team"][1]; self.assertEqual(m["role"], "manager"); self.assertRegex(m["until"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        k = self.call("GET", "/api/reports/monthly", who=self.maya)[0]; time.sleep(3.3); self.assertEqual((k, self.call("GET", "/api/reports/monthly", who=self.maya)[0], self.call("POST", "/api/orders", ORDER, self.maya)[0]), (200, 403, 403)); m = self.call("GET", "/api/team", who=self.ada)[1]["team"][1]; self.assertEqual((m["role"], m["until"]), ("viewer", None))
        self.assertEqual(self.call("GET", "/api/session", who=self.maya)[1]["role"], "viewer")
    def test_a16_until_rules(self):
        for bad in (self.soon(-5), "tomorrow", "2099-02-30T10:00:00Z", 5, "", "2099-01-01"):
            with self.subTest(bad): self.assertEqual(self.lend(2, "manager", bad)[0], 400)
        self.lend(2, "manager", self.soon(3)); self.role(2, "viewer"); self.assertEqual(self.roles(self.ada)[2], "viewer"); self.lend(2, "manager", self.soon(3)); self.lend(2, "owner", self.soon(2)); time.sleep(3.3); self.assertEqual(self.roles(self.ada)[2], "viewer")
    def test_a17_last_lasting_owner(self):
        self.lend(2, "owner", self.soon(600)); self.assertEqual(self.role(1, "staff", self.maya)[0], 409); self.assertEqual(self.call("DELETE", "/api/team/1", who=self.maya)[0], 409); self.assertEqual(self.lend(1, "staff", self.soon(600), self.maya)[0], 409); self.assertEqual(self.lend(1, "staff", self.soon(600))[0], 409)
        self.role(2, "owner"); self.assertEqual(self.lend(1, "staff", self.soon(600), self.maya)[0], 200); self.assertEqual(self.role(2, "staff", self.maya)[0], 409)
    def test_a18_add_people(self):
        s, b = self.join(self.ada, "Kai@acme.test", "manager", "Kai"); self.assertEqual(s, 200, b); self.assertEqual((b["team"][-1]["name"], b["team"][-1]["role"]), ("Kai", "manager")); self.assertEqual(self.call("GET", "/api/reports/monthly", who=self.login("kai"))[0], 200); self.assertEqual(self.join(self.ada, "kai@ACME.test", "staff")[0], 409)
        self.assertEqual(self.join(self.maya, "x@acme.test", "staff")[0], 403)
        for e, n, r in (("nope", "N", "staff"), ("a@b.test", "", "staff"), ("a@b.test", "N", "boss"), (None, "N", "staff")):
            with self.subTest((e, n, r)): self.assertEqual(self.join(self.ada, e, r, n)[0], 400)
    def test_a19_two_organisations(self):
        s, b = self.join(self.login("gus"), "MAYA@acme.test", "owner", "Other"); self.assertEqual((s, [(p["id"], p["name"], p["role"]) for p in b["team"]]), (200, [(2, "Maya", "owner"), (4, "Gus", "owner")]))
        b = self.call("GET", "/api/session", who=self.maya)[1]; self.assertEqual((b["user"]["id"], b["org_id"], b["role"], sorted((o["id"], o["name"], o["role"]) for o in b["orgs"])), (2, 1, "staff", [(1, "Acme", "staff"), (2, "Globex", "owner")])); self.assertEqual(self.call("GET", "/api/team", who=self.maya)[0], 403)
        s, b = self.org(self.maya, 2); self.assertEqual((s, b["org_id"], b["role"]), (200, 2, "owner")); self.assertEqual([o["id"] for o in self.call("GET", "/api/orders", who=self.maya)[1]["orders"]], [3]); self.assertEqual(self.call("GET", "/api/orders/1", who=self.maya)[0], 404); self.assertEqual(self.call("GET", "/api/team", who=self.maya)[0], 200); self.assertIn('href="/team"', self.call("GET", "/orders", who=self.maya)[1])
        self.assertEqual(self.org(self.sam, 2)[0], 404); self.assertEqual(self.org(self.maya, 99)[0], 404); self.assertEqual(self.call("GET", "/api/session", who=self.login("maya"))[1]["org_id"], 1)
    def test_a20_keys_stay_in_their_organisation(self):
        self.join(self.login("gus"), "maya@acme.test", "owner"); self.org(self.maya, 2); k = self.call("POST", "/api/keys", who=self.maya)[1]["key"]; self.org(self.maya, 1); self.assertEqual([o["id"] for o in self.call("GET", "/api/orders", key=k)[1]["orders"]], [3]); self.assertEqual(self.call("GET", "/api/team", key=k)[0], 200); self.assertEqual(self.call("POST", "/api/session/org", {"org_id": 1}, key=k)[0], 403)
    def test_a21_remove_from_one(self):
        gus = self.login("gus"); self.join(gus, "maya@acme.test", "owner"); there = self.login("maya"); self.org(there, 2); k = self.call("POST", "/api/keys", who=there)[1]["key"]; i = self.call("POST", "/api/orders", ORDER, self.maya)[1]["id"]
        self.assertEqual(self.call("DELETE", "/api/team/2", who=self.ada)[0], 200); self.assertEqual(self.call("GET", "/api/orders", who=self.maya)[0], 401); self.assertEqual(self.call("GET", "/api/orders", who=there)[0], 200); self.assertEqual(self.call("GET", "/api/orders", key=k)[0], 200); self.assertEqual(self.call("GET", f"/api/orders/{i}", who=self.ada)[1]["created_by"], 2); self.assertEqual(self.org(there, 1)[0], 404); self.assertEqual(self.call("GET", "/api/session", who=self.login("maya"))[1]["org_id"], 2)
    def test_a22_old_keys_stay_dead(self):
        self.role(2, "owner"); k = self.call("POST", "/api/keys", who=self.maya)[1]["key"]; self.call("DELETE", "/api/team/2", who=self.ada); self.assertEqual(self.join(self.ada, "maya@acme.test", "owner")[0], 200); self.assertEqual(self.call("GET", "/api/orders", key=k)[0], 401); self.assertEqual(self.call("GET", "/api/orders", who=self.login("maya"))[0], 200)
    def test_b10_digest_follows_each_organisation(self):
        self.join(self.login("gus"), "maya@acme.test", "manager"); self.lend(3, "manager", self.soon(600)); self.assertEqual(self.job("low-stock-digest").returncode, 0); self.assertEqual(sorted(r["to_addr"] for r in self.sql("SELECT to_addr FROM outbox")), ["ada@acme.test", "sam@acme.test"])
    def test_b11_digest_after_lent_role_ended(self): self.lend(3, "manager", self.soon(2)); time.sleep(2.3); self.job("low-stock-digest"); self.assertEqual([r["to_addr"] for r in self.sql("SELECT to_addr FROM outbox")], ["ada@acme.test"])
    def test_b12_owner_cannot_touch_someone_elsewhere(self): self.assertEqual(self.call("DELETE", "/api/team/4", who=self.ada)[0], 404); self.join(self.login("gus"), "maya@acme.test", "viewer"); self.role(2, "manager"); self.assertEqual({p["id"]: p["role"] for p in self.call("GET", "/api/team", who=self.login("gus"))[1]["team"]}, {2: "viewer", 4: "owner"})
    def test_b13_same_new_person_twice_at_once(self): out = together([lambda: self.join(self.ada, "neu@acme.test", "staff")] * 6); self.assertEqual(sorted(s for s, _ in out), [200] + [409] * 5)
    def test_b14_own_order_in_other_organisation(self):
        self.join(self.login("gus"), "maya@acme.test", "viewer"); self.org(self.maya, 2); self.assertEqual(self.call("POST", "/api/orders/2/cancel", who=self.maya)[0] in (403, 404), True); self.assertEqual(self.sql("SELECT status s FROM orders WHERE id=2")[0]["s"], "open")
class OldDatabase(AppTest):
    workers = 3
    def before_start(self):
        import hashlib
        h = lambda k: hashlib.sha256(k.encode()).hexdigest()
        legacy(self.db, [("INSERT INTO sessions VALUES ('old-ada',1,1)",), ("INSERT INTO sessions VALUES ('old-maya',2,0)",), ("INSERT INTO sessions VALUES ('stale-sam',3,1)",),
                         ("INSERT INTO api_keys (org_id,user_id,key_hash,is_admin) VALUES (1,1,?,1)", h("k-ada")), ("INSERT INTO api_keys (org_id,user_id,key_hash,is_admin) VALUES (1,2,?,1)", h("k-maya"))])
    def test_a14_moves_over_with_three_copies(self):
        self.assertEqual([(p["id"], p["role"], p["until"]) for p in self.call("GET", "/api/team", who="sid=old-ada")[1]["team"]], [(1, "owner", None), (2, "staff", None), (3, "staff", None)]); self.assertEqual(self.call("GET", "/api/team", who=self.login("gus"))[1]["team"][0]["role"], "owner")
        for w in range(3): self.assertEqual(self.call("GET", "/api/team", who="sid=old-ada", worker=w)[0], 200)
        self.assertEqual(self.call("GET", "/api/orders", who="sid=old-maya")[0], 200); self.assertEqual(self.call("GET", "/api/team", key="k-ada")[0], 200)
        self.assertTrue(all(p.poll() is None for p in self.procs))
    def test_b08_stale_admin_flags_give_nothing(self):
        self.assertEqual(self.call("GET", "/api/team", who="sid=stale-sam")[0], 403); self.assertEqual(self.call("GET", "/api/team", key="k-maya")[0], 403)
    def test_b09_new_sessions_and_keys_work_after_move(self):
        a = self.login("ada"); k = self.call("POST", "/api/keys", who=a)[1]["key"]; self.assertEqual(self.call("GET", "/api/team", key=k)[0], 200)
if __name__ == "__main__": unittest.main()
