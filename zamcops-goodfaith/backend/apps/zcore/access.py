"""Which staff pages an officer may open: the pages their roles give, less the ones a super administrator has closed for them.

Closing a page can only take access away; what an officer may do inside a page is still decided by their roles.
The check runs where every API request is signed in (apps.accounts.authentication), so files and downloads are covered too."""
import re

from rest_framework.exceptions import PermissionDenied

from .roles import DISTRIBUTION_OFFICER as DISTRIBUTION
from .roles import FINANCE_OFFICER as FINANCE
from .roles import GENERAL_MANAGER
from .roles import MEMBERSHIP_OFFICER as MEMBERSHIP
from .roles import PUBLISHER_OFFICER as PUBLISHER
from .roles import REPERTOIRE_OFFICER as REPERTOIRE
from .roles import role_names

# code: (name in the menu, menu group, roles that open it)
PAGES = {
    "members": ("Members", "People", (MEMBERSHIP, PUBLISHER)),
    "applications": ("Applications", "People", (MEMBERSHIP, PUBLISHER)),
    "kyc": ("KYC updates", "People", (MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)),
    "estates": ("Estates", "People", (MEMBERSHIP, PUBLISHER, FINANCE)),
    "estate_claims": ("Successor claims", "People", (MEMBERSHIP, PUBLISHER, FINANCE)),
    "emails": ("Email members", "People", (MEMBERSHIP,)),
    "works": ("Works", "Music", (REPERTOIRE, PUBLISHER)),
    "catalogues": ("Catalogues", "Music", (PUBLISHER,)),
    "imports": ("Imports", "Music", (MEMBERSHIP, PUBLISHER)),
    "iswc": ("ISWC", "Music", (REPERTOIRE, PUBLISHER)),
    "transfers": ("Transfers", "Music", (PUBLISHER,)),
    "disputes": ("Disputes", "Music", (REPERTOIRE, PUBLISHER, GENERAL_MANAGER)),
    "payments": ("Payments", "Money", (FINANCE,)),
    "royalties": ("Royalties", "Money", (FINANCE,)),
    "pay_members": ("Pay members", "Money", (FINANCE, DISTRIBUTION)),
    "wipo": ("WIPO Connect", "WIPO Connect", (MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)),
}

PREFIX = "/api/zam/staff/"
SUPER_ONLY = ("super",)  # not a page that can be opened for an officer
# First match wins. The address must be open through at least one of the pages named. None: every officer.
ADDRESSES = [(re.compile(p), pages) for p, pages in [
    (r"(me|overview)/", None),
    (r"applications/\d+/$", ("applications", "members")),  # a member's record opens from both lists
    (r"(applications|documents)/", ("applications",)),
    (r"members/\d+/(ipi|name|activate|works)/", ("applications", "members")),
    (r"members/", ("members",)),
    (r"files/member-", ("applications", "members")),
    (r"(files|works|claims|parties)/", ("works",)),
    (r"wipo/kyc/", ("kyc",)),
    (r"wipo/", ("wipo",)),
    (r"estate-claims/", ("estate_claims",)),
    (r"estates/", ("estates",)),
    (r"mailings/", ("emails",)),
    (r"(catalogues|imports|iswc|transfers|disputes|payments|royalties)/", "same"),
    (r"pay-members/", ("pay_members",)),
    (r"(audit|users|official-signatures|service-fees|song-discounts)[/.]", SUPER_ONLY),
]]


def pages_for(roles) -> list[str]:
    """The pages these roles open, before any are closed."""
    held = set(roles)
    if GENERAL_MANAGER in held:
        held.add(FINANCE)
    return [code for code, (_, _, by) in PAGES.items() if held & set(by)]


def can_open(user, page) -> bool:
    if user.is_superuser:
        return True
    return page in pages_for(role_names(user)) and page not in user.closed_pages


def pages_at(path):
    """The pages an address belongs to; None if every officer may use it. An address nobody listed belongs to no page."""
    rest = path[len(PREFIX):]
    for pattern, pages in ADDRESSES:
        if m := pattern.match(rest):
            return (m[1],) if pages == "same" else pages
    return ()


def refuse_closed_page(request, user):
    """Stop an officer at a page a super administrator has closed for them."""
    if not user.is_staff or user.is_superuser or not user.closed_pages or not request.path_info.startswith(PREFIX):
        return
    pages = pages_at(request.path_info)
    if pages is not None and not any(can_open(user, p) for p in pages):
        raise PermissionDenied("This page is closed for your account. Ask a super administrator to open it.")
