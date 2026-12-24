import json
import base64
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen


_test_home = tempfile.TemporaryDirectory()
os.environ["K3I_DB_PATH"] = os.path.join(_test_home.name, "import.sqlite3")
import server


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        server.STORE = server.Store(os.path.join(self.temp.name, "team.sqlite3"))
        server.SETUP_TOKEN = "test-setup-code-for-the-first-owner"
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def request(self, method, path, body=None, cookie=None, extra_headers=None):
        headers = {"Content-Type": "application/json"}
        headers.update(extra_headers or {})
        if cookie:
            headers["Cookie"] = cookie
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            response = urlopen(req)
        except HTTPError as error:
            response = error
        return response.status, json.loads(response.read()), response.headers

    def bootstrap(self):
        status, body, headers = self.request("POST", "/api/bootstrap", {
            "setupToken": server.SETUP_TOKEN,
            "teamName": "Tim Uji",
            "name": "Owner",
            "email": "owner@example.test",
            "password": "secure-test-password-2026",
        })
        self.assertEqual(status, 201)
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        return body, cookie

    def test_team_members_share_rab_and_prices(self):
        owner, owner_cookie = self.bootstrap()
        self.assertEqual(owner["user"]["role"], "owner")
        self.assertIn("HttpOnly", self.request("POST", "/api/login", {
            "email": "owner@example.test", "password": "secure-test-password-2026"
        })[2]["Set-Cookie"])

        status, body, _ = self.request("POST", "/api/invites", {
            "role": "supplier", "days": 7
        }, owner_cookie)
        self.assertEqual(status, 201)
        status, joined, headers = self.request("POST", "/api/register", {
            "invite": body["invite"], "name": "Supplier", "email": "supplier@example.test",
            "password": "secure-supplier-password-2026",
        })
        self.assertEqual(status, 201)
        supplier_cookie = headers["Set-Cookie"].split(";", 1)[0]

        status, rab, _ = self.request("PATCH", "/api/rab/3", {"add": 5}, supplier_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(next(row["q"] for row in rab["items"] if row["id"] == 3), 45)

        status, prices, _ = self.request("POST", "/api/items/3/price", {
            "tier": 1, "materials": 70000, "labor": 1000
        }, supplier_cookie)
        self.assertEqual(status, 200)
        status, shared_rab, _ = self.request("GET", "/api/rab", cookie=owner_cookie)
        status2, shared_prices, _ = self.request("GET", "/api/items", cookie=owner_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(status2, 200)
        self.assertEqual(next(row["q"] for row in shared_rab["items"] if row["id"] == 3), 45)
        self.assertEqual(next(item["b"][1] for item in shared_prices["items"] if item["id"] == 3), 70000)
        self.assertEqual(joined["user"]["team_name"], "Tim Uji")
        status, _, _ = self.request("POST", "/api/register", {
            "invite": body["invite"], "name": "Duplicate", "email": "duplicate@example.test",
            "password": "secure-duplicate-password-2026",
        })
        self.assertEqual(status, 400)
        server.STORE = server.Store(os.path.join(self.temp.name, "team.sqlite3"))
        status, persisted_rab, _ = self.request("GET", "/api/rab", cookie=owner_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(next(row["q"] for row in persisted_rab["items"] if row["id"] == 3), 45)

    def test_auth_required_and_invite_is_single_use(self):
        status, _, _ = self.request("GET", "/api/rab")
        self.assertEqual(status, 401)
        _, owner_cookie = self.bootstrap()
        status, body, _ = self.request("POST", "/api/register", {
            "invite": "x" * 40, "name": "A", "email": "a@example.test",
            "password": "secure-account-password-2026",
        })
        self.assertEqual(status, 400)
        status, _, _ = self.request("POST", "/api/invites", {"role": "owner"}, owner_cookie)
        self.assertEqual(status, 400)

    def test_profile_and_quantity_validation(self):
        _, cookie = self.bootstrap()
        status, _, _ = self.request("POST", "/api/rab/3", {"quantity": -5}, cookie)
        self.assertEqual(status, 400)
        status, profile, _ = self.request("POST", "/api/profile", {"name": "Nama Baru"}, cookie)
        self.assertEqual(status, 200)
        self.assertEqual(profile["user"]["name"], "Nama Baru")
        status, _, _ = self.request("POST", "/api/bootstrap", {
            "setupToken": server.SETUP_TOKEN,
            "teamName": "Tim Kedua", "name": "Owner Dua", "email": "owner2@example.test",
            "password": "secure-second-password-2026",
        })
        self.assertEqual(status, 409)

    def test_expanded_catalog_is_shared_and_backfills_missing_items(self):
        _, owner_cookie = self.bootstrap()
        status, catalog, _ = self.request("GET", "/api/items", cookie=owner_cookie)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(catalog["items"]), 100)
        self.assertIn("Kusen kayu jati", {item["n"] for item in catalog["items"]})
        newest_id = server.ITEMS[-1][0]
        db_path = server.STORE.path
        with server.STORE.connect() as db:
            db.execute("DELETE FROM items WHERE team_id=1 AND id=?", (newest_id,))
        server.STORE = server.Store(db_path)
        status, migrated, _ = self.request("GET", "/api/items", cookie=owner_cookie)
        self.assertEqual(status, 200)
        self.assertIn(newest_id, {item["id"] for item in migrated["items"]})

    def test_team_feed_uploads_media_and_shares_likes_and_comments(self):
        _, owner_cookie = self.bootstrap()
        status, invite, _ = self.request("POST", "/api/invites", {
            "role": "supplier", "days": 7
        }, owner_cookie)
        self.assertEqual(status, 201)
        status, _, headers = self.request("POST", "/api/register", {
            "invite": invite["invite"], "name": "Supplier", "email": "feed@example.test",
            "password": "secure-feed-password-2026",
        })
        self.assertEqual(status, 201)
        supplier_cookie = headers["Set-Cookie"].split(";", 1)[0]
        image = base64.b64encode(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        ).decode()
        status, posted, _ = self.request("POST", "/api/posts", {
            "kind": "foto", "project": "Rumah Tim", "caption": "Pekerjaan pondasi dimulai.",
            "media_type": "image/png", "media": image,
        }, owner_cookie)
        self.assertEqual(status, 201)
        post = posted["posts"][0]
        self.assertEqual(post["author"], "Owner")
        status, supplier_posts, _ = self.request("GET", "/api/posts", cookie=supplier_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(supplier_posts["posts"][0]["id"], post["id"])
        status, liked, _ = self.request(
            "POST", f"/api/posts/{post['id']}/likes", {}, supplier_cookie
        )
        self.assertEqual(status, 200)
        self.assertTrue(liked["posts"][0]["liked"])
        status, commented, _ = self.request(
            "POST", f"/api/posts/{post['id']}/comments",
            {"text": "Siap, kami pantau progresnya."}, supplier_cookie
        )
        self.assertEqual(status, 201)
        self.assertEqual(commented["posts"][0]["comments"][0]["author"], "Supplier")
        status, owner_posts, _ = self.request("GET", "/api/posts", cookie=owner_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(owner_posts["posts"][0]["likes"], 1)
        self.assertFalse(owner_posts["posts"][0]["liked"])
        media_response = urlopen(Request(
            self.base + post["media_url"], headers={"Cookie": owner_cookie}
        ))
        self.assertEqual(media_response.headers["Content-Type"], "image/png")
        self.assertTrue(media_response.read().startswith(b"\x89PNG"))
        status, _, _ = self.request("GET", "/api/posts")
        self.assertEqual(status, 401)

    def test_static_site_hides_server_files_and_sets_security_headers(self):
        response = urlopen(self.base + "/")
        html = response.read().decode()
        self.assertIn("Konstruksi 3in1", html)
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        try:
            urlopen(self.base + "/server.py")
            self.fail("Backend source must not be served as a static file.")
        except HTTPError as error:
            self.assertEqual(error.code, 404)


if __name__ == "__main__":
    unittest.main()
