"""Catalogue de permissions `module:action`, déclaré dans le code puis synchronisé en base."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PermissionDef:
    module: str
    action: str
    description: str

    @property
    def code(self) -> str:
        return f"{self.module}:{self.action}"


# Actions distinctes réellement utilisées par les modules.
ACTIONS: dict[str, str] = {
    "view": "Consulter",
    "create": "Créer",
    "update": "Modifier",
    "delete": "Supprimer",
    "export": "Exporter",
    "validate": "Valider",
    "cancel": "Annuler",
}

MODULES: dict[str, str] = {
    "dashboard": "Tableau de bord",
    "pos": "Point de vente",
    "sales": "Ventes",
    "invoices": "Factures",
    "customers": "Clients",
    "suppliers": "Fournisseurs",
    "products": "Articles",
    "categories": "Catégories",
    "stock": "Stock",
    "cash": "Caisse",
    "purchases": "Achats",
    "payments": "Paiements",
    "taxes": "Taxes",
    "numbering": "Numérotation",
    "users": "Utilisateurs",
    "roles": "Rôles et permissions",
    "companies": "Sociétés et sites",
    "reports": "Rapports",
    "audit": "Journal d'audit",
    "settings": "Paramètres",
    "sage": "Export comptable Sage",
}

# Permissions non couvertes par la matrice standard module x action.
EXTRA_PERMISSIONS: tuple[PermissionDef, ...] = (
    PermissionDef("stock", "adjust", "Ajuster le stock (entrée/sortie manuelle)"),
    PermissionDef("stock", "view_costs", "Consulter les coûts (CMUP) et la valeur du stock"),
    PermissionDef("cash", "open", "Ouvrir une session de caisse"),
    PermissionDef("cash", "close", "Clôturer une session de caisse"),
    PermissionDef("cash", "movement", "Enregistrer une entrée ou une sortie de caisse"),
    PermissionDef("cash", "view_all", "Consulter les sessions de caisse de tous les caissiers"),
    PermissionDef("users", "reset_password", "Réinitialiser un mot de passe"),
    PermissionDef("roles", "assign", "Affecter des rôles aux utilisateurs"),
    PermissionDef("customers", "view_balances", "Consulter les soldes et créances clients"),
)

# Modules où toutes les actions ne s'appliquent pas.
_MODULE_ACTIONS: dict[str, tuple[str, ...]] = {
    "dashboard": ("view",),
    "reports": ("view", "export"),
    "audit": ("view", "export"),
    "settings": ("view", "update"),
    "taxes": ("view", "create", "update", "delete"),
    "numbering": ("view", "update"),
    "roles": ("view", "create", "update", "delete"),
    "companies": ("view", "create", "update", "delete"),
    "payments": ("view", "create", "cancel"),
}

DEFAULT_ACTIONS: tuple[str, ...] = tuple(ACTIONS)


def permission_catalog() -> list[PermissionDef]:
    """Catalogue complet, stable et trié (source de vérité de la synchronisation)."""
    catalog: list[PermissionDef] = []
    for module in MODULES:
        actions = _MODULE_ACTIONS.get(module, DEFAULT_ACTIONS)
        for action in actions:
            catalog.append(PermissionDef(module, action, f"{ACTIONS[action]} — {MODULES[module]}"))
    catalog.extend(EXTRA_PERMISSIONS)
    return catalog


ALL_PERMISSION_CODES: frozenset[str] = frozenset(p.code for p in permission_catalog())


# Rôles système livrés par le seed : code → permissions ("*" = toutes).
DEFAULT_ROLES: dict[str, dict[str, object]] = {
    "super_admin": {"name": "Super administrateur", "permissions": "*"},
    "admin": {"name": "Administrateur", "permissions": "*"},
    "manager": {
        "name": "Gérant",
        "permissions": [
            "dashboard:view",
            "pos:view",
            "pos:create",
            "sales:*",
            "invoices:*",
            "customers:*",
            "suppliers:*",
            "products:*",
            "categories:*",
            "stock:*",
            "stock:adjust",
            "cash:*",
            "purchases:*",
            "payments:*",
            "taxes:view",
            "numbering:view",
            "users:view",
            "users:create",
            "users:update",
            "roles:view",
            "companies:view",
            "reports:view",
            "reports:export",
            "audit:view",
            "settings:view",
        ],
    },
    "cashier": {
        "name": "Caissier",
        "permissions": [
            "dashboard:view",
            "pos:*",
            "sales:view",
            "sales:create",
            "sales:cancel",
            "invoices:view",
            "invoices:create",
            "customers:view",
            "customers:create",
            "products:view",
            "stock:view",
            "cash:view",
            "cash:open",
            "cash:close",
            "cash:movement",
            "payments:view",
            "payments:create",
        ],
    },
    "storekeeper": {
        "name": "Magasinier",
        "permissions": [
            "dashboard:view",
            "products:view",
            "products:create",
            "products:update",
            "categories:view",
            "stock:*",
            "stock:adjust",
            "purchases:view",
            "purchases:create",
            "purchases:update",
            "purchases:validate",
            "suppliers:view",
        ],
    },
    "accountant": {
        "name": "Comptable",
        "permissions": [
            "dashboard:view",
            "sales:view",
            "invoices:*",
            "customers:view",
            "customers:view_balances",
            "suppliers:view",
            "payments:*",
            "taxes:*",
            "reports:view",
            "reports:export",
            "audit:view",
            "audit:export",
            "sage:*",
        ],
    },
}


def expand_permissions(patterns: list[str]) -> set[str]:
    """Développe les jokers `module:*` en codes concrets."""
    result: set[str] = set()
    for pattern in patterns:
        if pattern == "*":
            result |= ALL_PERMISSION_CODES
        elif pattern.endswith(":*"):
            prefix = pattern[:-1]
            result |= {code for code in ALL_PERMISSION_CODES if code.startswith(prefix)}
        elif pattern in ALL_PERMISSION_CODES:
            result.add(pattern)
    return result
