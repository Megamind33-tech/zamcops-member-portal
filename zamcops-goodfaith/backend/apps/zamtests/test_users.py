from django.contrib.auth.models import Group
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.zcore.models import AuditLog

from .helpers import make_member, make_super
from .test_staff_api import S, cl, officer

U = f"{S}/users/"


def admin(email="boss@example.zm"):
    u = make_super(email)
    u.is_2fa_enabled = True
    u.save()
    return u


class UserManagementTests(TestCase):
    def setUp(self):
        self.boss = admin()
        self.c = cl(self.boss)

    def test_only_super_admin(self):
        off = officer("MEMBERSHIP_OFFICER")
        self.assertEqual(cl(off).get(U).status_code, 403)
        self.assertEqual(APIClient().get(U).status_code, 401)
        no2fa = make_super("lazy@example.zm")
        self.assertEqual(cl(no2fa).get(U).status_code, 403)

    def test_list_and_filter(self):
        officer("FINANCE_OFFICER")
        make_member()
        r = self.c.get(U).data
        self.assertEqual(r["total"], 3)
        self.assertEqual({x["kind"] for x in r["results"]}, {"staff", "member"})
        self.assertEqual(self.c.get(U + "?kind=member").data["total"], 1)
        self.assertEqual(self.c.get(U + "?q=finance").data["total"], 1)
        self.assertEqual(len(r["roles"]), 6)

    def test_add_staff(self):
        r = self.c.post(U, {"email": "Jane@ZAMCOPS.org", "name": "Jane Banda", "roles": ["MEMBERSHIP_OFFICER", "NOPE"]}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["user"]["roles"][0]["code"], "MEMBERSHIP_OFFICER")
        self.assertEqual(len(r.data["user"]["roles"]), 1)
        self.assertEqual(APIClient().post("/api/auth/login/", {"username": "jane@zamcops.org", "password": ""}, format="json").status_code, 400)  # nothing until they choose a password
        self.assertTrue(AuditLog.objects.filter(action="user.created").exists())
        self.assertEqual(self.c.post(U, {"email": "jane@zamcops.org", "name": "J", "roles": ["FINANCE_OFFICER"]}, format="json").status_code, 409)
        self.assertEqual(self.c.post(U, {"email": "x@y.zm", "name": "X", "roles": []}, format="json").status_code, 400)

    def test_roles_suspend_restore(self):
        off = officer("MEMBERSHIP_OFFICER")
        tok = Token.objects.get_or_create(user=off)[0]
        r = self.c.post(f"{U}{off.id}/set_roles/", {"roles": ["FINANCE_OFFICER"]}, format="json")
        self.assertEqual([x["code"] for x in r.data["user"]["roles"]], ["FINANCE_OFFICER"])
        self.c.post(f"{U}{off.id}/suspend/")
        off.refresh_from_db()
        self.assertFalse(off.is_active)
        self.assertFalse(Token.objects.filter(pk=tok.pk).exists())
        self.c.post(f"{U}{off.id}/restore/")
        off.refresh_from_db()
        self.assertTrue(off.is_active)

    def test_reset_password_and_2fa(self):
        off = officer("REPERTOIRE_OFFICER")
        r = self.c.post(f"{U}{off.id}/reset_password/")
        self.assertIn("temporary_password", r.data)
        off.refresh_from_db()
        self.assertTrue(off.check_password(r.data["temporary_password"]))
        self.c.post(f"{U}{off.id}/reset_2fa/")
        off.refresh_from_db()
        self.assertFalse(off.is_2fa_enabled)
        self.assertNotIn("temporary_password", str(AuditLog.objects.filter(action="user.reset_password").values_list("data", flat=True)))

    def test_cannot_lock_out_last_admin_or_self(self):
        self.assertEqual(self.c.post(f"{U}{self.boss.id}/suspend/").status_code, 409)
        other = admin("two@example.zm")
        self.assertEqual(self.c.post(f"{U}{other.id}/revoke_super/").status_code, 409)  # they would be left with no page at all
        self.assertTrue(User.objects.get(pk=other.pk).is_superuser)
        r = self.c.post(f"{U}{other.id}/revoke_super/", {"roles": ["GENERAL_MANAGER"]}, format="json")
        self.assertEqual((r.status_code, [x["code"] for x in r.data["user"]["roles"]]), (200, ["GENERAL_MANAGER"]))
        self.assertEqual(cl(other).get(U).status_code, 403)
        self.assertEqual(cl(other).get("/api/zam/staff/service-fees/").status_code, 403)
        me = cl(other).get("/api/zam/staff/me/").data["areas"]
        self.assertTrue(me["payments"] and me["royalties"] and me["pay_members"])
        self.assertFalse(me["audit"] or me["users"])
        self.assertEqual(cl(other).get("/api/zam/staff/overview/").status_code, 200)

    def test_roles_are_saved_even_if_the_database_has_none_yet(self):
        u = officer("FINANCE_OFFICER")
        Group.objects.all().delete()
        r = self.c.post(f"{U}{u.id}/set_roles/", {"roles": ["GENERAL_MANAGER"]}, format="json")
        self.assertEqual([x["code"] for x in r.data["user"]["roles"]], ["GENERAL_MANAGER"])
        self.assertEqual(cl(u).get("/api/zam/staff/payments/").status_code, 200)

    def test_roles_are_created_when_debug_is_off(self):
        """Signals drop a lambda unless DEBUG is on, which once left the live server without any officer role."""
        from django.db.models.signals import post_migrate

        from apps.zcore import apps as zcore
        self.assertIn(zcore._sync_roles, [r[1]() for r in post_migrate.receivers if r[0][0] == "zcore.sync_roles"])
        Group.objects.all().delete()
        zcore._sync_roles()
        self.assertEqual(Group.objects.count(), 6)

    def test_an_officer_without_a_role_is_told_what_to_do(self):
        u = officer("FINANCE_OFFICER")
        u.groups.clear()
        r = cl(u).get("/api/zam/staff/overview/")
        self.assertEqual(r.status_code, 403)
        self.assertIn("no role yet", r.data["detail"])
        self.assertEqual(self.c.post(f"{U}{u.id}/set_roles/", {"roles": ["GENERAL_MANAGER"], "closed_pages": []}, format="json").status_code, 200)
        self.assertEqual(cl(u).get("/api/zam/staff/overview/").status_code, 200)

    def test_member_roles_refused_and_grant_needs_2fa(self):
        m = make_member()
        self.assertEqual(self.c.post(f"{U}{m.user.id}/set_roles/", {"roles": ["FINANCE_OFFICER"]}, format="json").status_code, 409)
        off = officer("FINANCE_OFFICER", twofa=False)
        self.assertEqual(self.c.post(f"{U}{off.id}/grant_super/").status_code, 409)
        off2 = officer("PUBLISHER_OFFICER", email="p2@example.zm")
        self.assertEqual(self.c.post(f"{U}{off2.id}/grant_super/").status_code, 200)

    def test_detail_has_history(self):
        off = officer("FINANCE_OFFICER")
        self.c.post(f"{U}{off.id}/reset_password/")
        d = self.c.get(f"{U}{off.id}/").data
        self.assertEqual(d["history"][0]["action"], "user.reset_password")

    def test_group_named_super_admin_grants_nothing(self):
        from django.contrib.auth.models import Group
        off = officer("FINANCE_OFFICER")
        off.groups.add(Group.objects.get_or_create(name="SUPER_ADMIN")[0])
        self.assertEqual(cl(off).get(U).status_code, 403)
        self.assertEqual([r["code"] for r in cl(off).get(f"{S}/me/").data["roles"]], ["FINANCE_OFFICER"])


class NameTests(TestCase):
    def test_an_officer_changes_their_own_name(self):
        o = officer("FINANCE_OFFICER")
        c = cl(o)
        self.assertEqual(c.get(f"{S}/me/").data["name"], o.email)
        for wrong in ("", "x", "me@example.zm", "123", "a" * 81):
            self.assertEqual(c.patch(f"{S}/me/", {"name": wrong}, format="json").status_code, 400)
        self.assertEqual(c.patch(f"{S}/me/", {"name": "  Jane   Test Banda "}, format="json").data["name"], "Jane Test Banda")
        self.assertEqual(AuditLog.objects.get(action="user.set_name").actor_label, f"Jane Test Banda ({o.email})")
        self.assertEqual(cl(make_member().user).patch(f"{S}/me/", {"name": "Not Staff"}, format="json").status_code, 403)

    def test_super_admin_names_officers_but_not_members(self):
        boss, o, m = admin(), officer("FINANCE_OFFICER"), make_member()
        c = cl(boss)
        for u in (o, boss):
            self.assertEqual(c.post(f"{U}{u.id}/set_name/", {"name": "New Name"}, format="json").data["user"]["name"], "New Name")
        self.assertEqual(c.post(f"{U}{m.user_id}/set_name/", {"name": "New Name"}, format="json").status_code, 409)
        self.assertEqual(cl(o).post(f"{U}{boss.id}/set_name/", {"name": "Other"}, format="json").status_code, 403)

    def test_membership_officer_corrects_a_members_name(self):
        from apps.repertoire.services import party_for_member
        from apps.zcore.models import Notification

        m = make_member(legal_name="Grase Test")
        party_for_member(m)
        url, body = f"{S}/members/{m.id}/name/", {"legal_name": "Grace Test", "stage_name": "Gee", "reason": "Spelling on the NRC"}
        self.assertEqual(cl(officer("FINANCE_OFFICER")).post(url, body, format="json").status_code, 403)
        c = cl(officer("MEMBERSHIP_OFFICER"))
        self.assertEqual(c.post(url, {**body, "reason": ""}, format="json").status_code, 400)
        self.assertEqual(c.post(url, {**body, "legal_name": " "}, format="json").status_code, 400)
        self.assertEqual(c.post(url, body, format="json").status_code, 200)
        self.assertEqual(c.post(url, body, format="json").status_code, 409)
        m.refresh_from_db()
        self.assertEqual((m.legal_name, m.stage_name, party_for_member(m).name), ("Grace Test", "Gee", "Grace Test"))
        self.assertTrue(Notification.objects.filter(user=m.user, title="Your name was corrected").exists())
        self.assertTrue(AuditLog.objects.filter(action="member.set_name").exists())
