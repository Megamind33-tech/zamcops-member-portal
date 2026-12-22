"""A super administrator chooses which pages each officer may open."""
import re

from django.test import Client, TestCase
from django.urls import get_resolver

from apps.zcore.access import ADDRESSES, PAGES, PREFIX, pages_at, pages_for
from apps.zcore.models import AuditLog
from apps.zcore.roles import ROLE_PERMISSIONS

from .helpers import make_member
from .test_staff_api import S, cl, officer
from .test_users import U, admin


def staff_addresses():
    def walk(patterns, before=""):
        for p in patterns:
            here = before + str(p.pattern)
            if hasattr(p, "url_patterns"):
                yield from walk(p.url_patterns, here)
            elif ("/" + here).startswith(PREFIX):
                yield "/" + re.sub(r"<(\w+):\w+>", lambda m: "1" if m[1] == "int" else "x", here)
    return list(walk(get_resolver().url_patterns))


class ClosedPagesTests(TestCase):
    def setUp(self):
        self.boss = cl(admin())

    def close(self, u, roles, *pages):
        return self.boss.post(f"{U}{u.id}/set_roles/", {"roles": roles, "closed_pages": list(pages)}, format="json")

    def test_every_staff_address_belongs_to_a_page(self):
        urls = staff_addresses()
        self.assertGreater(len(urls), 90)
        for u in urls:
            pages = pages_at(u)
            self.assertNotEqual(pages, (), f"{u} is not listed in zcore.access")
            for p in pages or ():
                self.assertIn(p, [*PAGES, "super"], u)
        self.assertTrue(ADDRESSES)

    def test_no_closed_address_answers_even_for_an_officer_with_every_role(self):
        u = officer("GENERAL_MANAGER")
        from django.contrib.auth.models import Group
        u.groups.set(Group.objects.filter(name__in=ROLE_PERMISSIONS))
        u.closed_pages = list(PAGES)
        u.save()
        c = cl(u)
        for url in staff_addresses():
            if pages_at(url) is None:
                continue
            for r in (c.get(url), c.post(url, {}, format="json")):
                self.assertEqual(r.status_code, 403, url)
        self.assertEqual(c.get(f"{S}/overview/").data, {})
        me = c.get(f"{S}/me/").data["areas"]
        self.assertFalse(any(me.values()), me)

    def test_closing_one_page_leaves_the_others(self):
        u = officer("FINANCE_OFFICER")
        c = cl(u)
        self.assertEqual(c.get(f"{S}/royalties/").status_code, 200)
        r = self.close(u, ["FINANCE_OFFICER"], "royalties", "nonsense")
        self.assertEqual(r.data["user"]["closed_pages"], ["royalties"])
        self.assertEqual(c.get(f"{S}/royalties/").status_code, 403)
        self.assertIn("closed for your account", c.get(f"{S}/royalties/").data["detail"])
        self.assertEqual(c.get(f"{S}/payments/").status_code, 200)
        me = c.get(f"{S}/me/").data["areas"]
        self.assertFalse(me["royalties"])
        self.assertTrue(me["payments"])
        self.assertIn("Closed pages: Royalties", AuditLog.objects.filter(action="user.set_roles").latest("pk").summary)
        self.close(u, ["FINANCE_OFFICER"])
        self.assertEqual(c.get(f"{S}/royalties/").status_code, 200)

    def test_saving_roles_alone_keeps_closed_pages(self):
        u = officer("FINANCE_OFFICER")
        self.close(u, ["FINANCE_OFFICER"], "royalties")
        self.boss.post(f"{U}{u.id}/set_roles/", {"roles": ["FINANCE_OFFICER", "MEMBERSHIP_OFFICER"]}, format="json")
        u.refresh_from_db()
        self.assertEqual(u.closed_pages, ["royalties"])

    def test_opening_a_page_never_gives_more_than_the_role(self):
        u = officer("DISTRIBUTION_OFFICER")
        self.close(u, ["DISTRIBUTION_OFFICER"], "payments")
        self.close(u, ["DISTRIBUTION_OFFICER"])
        self.assertEqual(cl(u).get(f"{S}/payments/").status_code, 403)
        self.assertEqual(pages_for(["DISTRIBUTION_OFFICER"]), ["pay_members"])

    def test_at_least_one_page_stays_open(self):
        u = officer("DISTRIBUTION_OFFICER")
        self.assertEqual(self.close(u, ["DISTRIBUTION_OFFICER"], "pay_members").status_code, 400)
        r = self.boss.post(U, {"email": "a@b.zm", "name": "A B", "roles": ["DISTRIBUTION_OFFICER"], "closed_pages": ["pay_members"]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_new_staff_can_start_with_pages_closed(self):
        r = self.boss.post(U, {"email": "a@b.zm", "name": "A B", "roles": ["MEMBERSHIP_OFFICER"], "closed_pages": ["emails"]}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["user"]["closed_pages"], ["emails"])
        pages = {p["code"]: p for p in self.boss.get(U).data["pages_list"]}
        self.assertEqual(set(pages), set(PAGES))
        self.assertIn("GENERAL_MANAGER", pages["payments"]["roles"])

    def test_a_member_record_opens_from_members_without_deciding_applications(self):
        m = make_member()
        u = officer("MEMBERSHIP_OFFICER")
        self.close(u, ["MEMBERSHIP_OFFICER"], "applications")
        c = cl(u)
        self.assertEqual(c.get(f"{S}/applications/{m.pk}/").status_code, 200)
        self.assertEqual(c.get(f"{S}/applications/").status_code, 403)
        self.assertEqual(c.post(f"{S}/applications/{m.pk}/approve/").status_code, 403)

    def test_an_admin_site_session_is_no_way_round(self):
        u = officer("FINANCE_OFFICER")
        c = Client()
        c.force_login(u)
        self.assertEqual(c.get("/admin/").status_code, 200)
        self.assertEqual(c.get(f"{S}/royalties/").status_code, 200)
        self.close(u, ["FINANCE_OFFICER"], "royalties")
        self.assertEqual(c.get("/admin/").status_code, 302)
        self.assertEqual(c.get(f"{S}/royalties/").status_code, 403)

    def test_only_a_super_admin_can_close_pages_and_never_their_own(self):
        u = officer("FINANCE_OFFICER")
        self.assertEqual(cl(u).post(f"{U}{u.id}/set_roles/", {"roles": ["FINANCE_OFFICER"], "closed_pages": []}, format="json").status_code, 403)
        me = self.boss.get(U + "?q=boss").data["results"][0]
        self.assertEqual(self.boss.post(f"{U}{me['id']}/set_roles/", {"roles": [], "closed_pages": ["works"]}, format="json").status_code, 409)
