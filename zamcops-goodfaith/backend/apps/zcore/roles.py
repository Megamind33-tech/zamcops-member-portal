"""ZAMCOPS officer roles, as Django groups with explicit model permissions.

SUPER_ADMIN is simply `is_superuser`. The others are groups created (and kept
in line with this table) after every migration, so a deployment can never drift
from what is written here. Add a permission here, deploy, and it is applied.
"""
from django.contrib.auth.models import Group, Permission

MEMBERSHIP_OFFICER = "MEMBERSHIP_OFFICER"
REPERTOIRE_OFFICER = "REPERTOIRE_OFFICER"
FINANCE_OFFICER = "FINANCE_OFFICER"
PUBLISHER_OFFICER = "PUBLISHER_OFFICER"
DISTRIBUTION_OFFICER = "DISTRIBUTION_OFFICER"
GENERAL_MANAGER = "GENERAL_MANAGER"

ROLE_LABELS = {
    "SUPER_ADMIN": "Super administrator",
    MEMBERSHIP_OFFICER: "Membership officer",
    REPERTOIRE_OFFICER: "Repertoire officer",
    FINANCE_OFFICER: "Finance officer",
    PUBLISHER_OFFICER: "Publisher officer",
    DISTRIBUTION_OFFICER: "Distributions officer",
    GENERAL_MANAGER: "General manager",
}

# role -> {app_label.model: [actions]}
ROLE_PERMISSIONS = {
    MEMBERSHIP_OFFICER: {
        "memberships.member": ["view", "change"],
        "memberships.memberdocument": ["view", "change"],
        "memberships.membershipperiod": ["view"],
        "payments.payment": ["view"],
        "zcore.notification": ["add"],
    },
    PUBLISHER_OFFICER: {
        "memberships.member": ["view", "change"],
        "memberships.memberdocument": ["view", "change"],
        "memberships.representative": ["view"],
        "repertoire.cataloguesubmission": ["view", "change"],
        "repertoire.work": ["view", "change"],
        "repertoire.party": ["view"],
        "repertoire.rightsclaim": ["view", "change"],
        "repertoire.contribution": ["view"],
        "repertoire.workdocument": ["view"],
        "repertoire.recordingreference": ["view"],
        "repertoire.iswcrecord": ["view", "add", "change"],
        "repertoire.iswcevent": ["view"],
        "payments.payment": ["view"],
    },
    REPERTOIRE_OFFICER: {
        "repertoire.work": ["view", "change"],
        "repertoire.alternativetitle": ["view", "change"],
        "repertoire.party": ["view", "add", "change"],
        "repertoire.contribution": ["view", "add", "change"],
        "repertoire.rightsclaim": ["view", "add", "change"],
        "repertoire.workdocument": ["view"],
        "repertoire.recordingreference": ["view"],
        "repertoire.iswcrecord": ["view", "add", "change"],
        "repertoire.iswcevent": ["view"],
        "repertoire.cataloguesubmission": ["view"],
    },
    FINANCE_OFFICER: {
        "payments.payment": ["view"],
        "payments.transaction": ["view", "change"],
        "payments.refund": ["view", "add"],
        "payments.receipt": ["view"],
        "memberships.tariff": ["view"],
    },
    DISTRIBUTION_OFFICER: {"royalties.payoutrequest": ["view"]},  # pays members from what finance has released, and sees nothing else
}
ROLE_PERMISSIONS[GENERAL_MANAGER] = ROLE_PERMISSIONS[FINANCE_OFFICER]  # and can send money to the ZAMCOPS bank account


def _perms(spec):
    wanted = []
    for label, actions in spec.items():
        app, model = label.split(".")
        wanted += [f"{a}_{model}" for a in actions]
    return wanted, {label.split(".")[0] for label in spec}


def sync_roles():
    """Make each role's permissions exactly match ROLE_PERMISSIONS. Safe to run repeatedly.

    Permissions for later apps are created by Django on *their* post_migrate turn, which comes
    after ours, so create them here first; otherwise a fresh database gets empty roles."""
    from django.apps import apps
    from django.contrib.auth.management import create_permissions

    for cfg in apps.get_app_configs():
        create_permissions(cfg, verbosity=0)
    for role, spec in ROLE_PERMISSIONS.items():
        group, _ = Group.objects.get_or_create(name=role)
        perms = []
        for label, actions in spec.items():
            app, model = label.split(".")
            codenames = [f"{a}_{model}" for a in actions]
            found = list(Permission.objects.filter(content_type__app_label=app, content_type__model=model, codename__in=codenames))
            if len(found) != len(codenames):
                raise RuntimeError(f"Role {role}: permission(s) missing for {label} {actions}")
            perms += found
        group.permissions.set(perms)


def role_names(user) -> list[str]:
    """Staff roles held by a user: SUPER_ADMIN for superusers, otherwise their officer groups."""
    if not getattr(user, "is_authenticated", False):
        return []
    if user.is_superuser:
        return ["SUPER_ADMIN"]
    # Only the officer roles count. A group that merely happens to be called SUPER_ADMIN grants nothing.
    names = list(user.groups.filter(name__in=ROLE_PERMISSIONS).values_list("name", flat=True))
    if GENERAL_MANAGER in names and FINANCE_OFFICER not in names:
        names.append(FINANCE_OFFICER)  # the general manager is also the finance officer
    return names
