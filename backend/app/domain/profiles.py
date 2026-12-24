"""Approved access profiles, keyed by HR job code. System owners approve these, not the agent."""

from collections.abc import Iterable
from dataclasses import dataclass

TICKET_OWNER = "IT Access"
ROLE_OWNER = "People Operations"


@dataclass(frozen=True)
class AccessProfile:
    job_code: str
    role: str  # matches the role label on the knowledge documents
    day_one: tuple[str, ...]
    after_training: tuple[str, ...]
    owner_approval: tuple[str, ...]
    required_courses: tuple[str, ...]
    never_combined: tuple[frozenset[str], ...]
    conflict_rule: str
    training_rule: str
    owner: str
    guide: str


FINANCE = AccessProfile(
    job_code="FIN-RA2",
    role="finance",
    day_one=("Email", "Learning portal", "Close checklist", "Ledger reports"),
    after_training=("Ledger journal preparation", "Reconciliations"),
    owner_approval=("Bank portal", "Vendor records", "Contract archive"),
    required_courses=("Financial controls essentials", "Segregation of duties"),
    never_combined=(
        frozenset({"Ledger journal preparation", "Ledger journal approval"}),
        frozenset({"Vendor creation", "Vendor payment"}),
    ),
    conflict_rule="SOD-07",
    training_rule="TRN-04",
    owner="Ledger system owner",
    guide="Finance access profile",
)

ENGINEERING = AccessProfile(
    job_code="ENG-SE2",
    role="engineering",
    day_one=("Email", "Learning portal", "Issue tracker", "Documentation site", "Development environment"),
    after_training=("Team code repositories",),
    owner_approval=("Production systems",),
    required_courses=("Secure coding", "Change management"),
    never_combined=(frozenset({"Team code repositories", "Solo release"}),),
    conflict_rule="SOD-11",
    training_rule="TRN-05",
    owner="Engineering platform owner",
    guide="Engineering access profile",
)

_PROFILES = {profile.job_code: profile for profile in (FINANCE, ENGINEERING)}


def profile_for(job_code: str | None) -> AccessProfile | None:
    """Return the approved profile, or None. Never infer one from a name or department."""
    return _PROFILES.get((job_code or "").strip())


def owner_of(entitlement: str, default: str) -> str:
    """The owner of the system a permission belongs to, whatever role is asking for it."""
    for profile in _PROFILES.values():
        special = {
            *profile.after_training,
            *profile.owner_approval,
            *(n for pair in profile.never_combined for n in pair),
        }
        if entitlement in special:
            return profile.owner
    return default


@dataclass(frozen=True)
class Conflict:
    partner: str
    rule: str
    owner: str


def find_conflict(entitlement: str, others: Iterable[str]) -> Conflict | None:
    """Look for a forbidden partner. Every pair applies to everyone, not only to the role that lists it."""
    held = set(others) - {entitlement}
    for profile in _PROFILES.values():
        for pair in profile.never_combined:
            if entitlement in pair and (partners := pair & held):
                return Conflict(min(partners), profile.conflict_rule, profile.owner)
    return None


def is_restricted(entitlement: str) -> bool:
    return any(entitlement in pair for profile in _PROFILES.values() for pair in profile.never_combined)


def known_entitlements() -> tuple[str, ...]:
    names: dict[str, None] = {}
    for profile in _PROFILES.values():
        groups = (profile.day_one, profile.after_training, profile.owner_approval)
        for name in (n for group in groups for n in group):
            names[name] = None
        for pair in profile.never_combined:
            names.update(dict.fromkeys(sorted(pair)))
    return tuple(names)
