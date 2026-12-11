import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Pencil, Plus, Trash2 } from "lucide-react";

import { api, ApiError } from "@/api/client";
import type { PurchaseOrder, SupplierDetail, SupplierInvoice, SupplierPaymentRow } from "@/api/types";
import { AgingTable } from "@/components/suppliers/AgingTable";
import { ContactDialog } from "@/components/suppliers/ContactDialog";
import { SupplierFormDialog } from "@/components/suppliers/SupplierFormDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useMoney } from "@/hooks/use-money";
import { usePermissions } from "@/hooks/use-permissions";
import { cn } from "@/lib/utils";

const TABS = [
  { id: "infos", label: "Infos" },
  { id: "contacts", label: "Contacts" },
  { id: "articles", label: "Articles" },
  { id: "commandes", label: "Commandes" },
  { id: "factures", label: "Factures" },
  { id: "paiements", label: "Paiements" },
  { id: "releve", label: "Relevé" },
  { id: "balance", label: "Balance âgée" },
] as const;

type TabId = (typeof TABS)[number]["id"];

const ORDER_STATUS: Record<string, string> = {
  draft: "Brouillon",
  sent: "Envoyé",
  partially_received: "Partiel",
  received: "Reçu",
  cancelled: "Annulé",
};

const INVOICE_STATUS: Record<string, string> = {
  issued: "Émise",
  approved: "Approuvée",
  partially_paid: "Partiel",
  paid: "Payée",
  cancelled: "Annulée",
};

function formatDate(value: string | null | undefined) {
  return value ? new Date(value).toLocaleDateString("fr-FR") : "—";
}

function InfoRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b py-2 text-sm last:border-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-medium">{value}</span>
    </div>
  );
}

function LinkProductDialog({
  open,
  onOpenChange,
  supplierId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  supplierId: number;
}) {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [productId, setProductId] = useState("");
  const [reference, setReference] = useState("");
  const [price, setPrice] = useState("");
  const [leadTime, setLeadTime] = useState("");
  const [primary, setPrimary] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const productsQuery = useQuery({
    queryKey: ["products", "supplier-link", search],
    queryFn: () => api.products.list({ search, page_size: 20, sort: "name", order: "asc" }),
    enabled: open && search.trim().length >= 2,
  });

  const link = useMutation({
    mutationFn: () =>
      api.suppliers.linkProduct(supplierId, {
        product_id: Number(productId),
        supplier_reference: reference || null,
        purchase_price: price === "" ? null : price,
        lead_time_days: leadTime === "" ? null : Number(leadTime),
        is_primary: primary,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["supplier", supplierId] });
      onOpenChange(false);
      setProductId("");
      setReference("");
      setPrice("");
      setLeadTime("");
      setPrimary(false);
      setError(null);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Association impossible"),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Associer un article</DialogTitle>
          <DialogDescription>Prix d&apos;achat négocié, référence et délai chez ce fournisseur.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (!productId) {
              setError("Sélectionnez un article.");
              return;
            }
            link.mutate();
          }}
        >
          <div className="space-y-2">
            <Label htmlFor="link-search">Rechercher un article</Label>
            <Input
              id="link-search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setProductId("");
              }}
              placeholder="Code ou nom…"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="link-product">Article</Label>
            <select
              id="link-product"
              className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
              value={productId}
              onChange={(event) => setProductId(event.target.value)}
            >
              <option value="">—</option>
              {(productsQuery.data?.items ?? []).map((product) => (
                <option key={product.id} value={product.id}>
                  {product.code} — {product.name}
                </option>
              ))}
            </select>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="link-reference">Référence fournisseur</Label>
              <Input id="link-reference" value={reference} onChange={(event) => setReference(event.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="link-price">Prix d&apos;achat</Label>
              <Input
                id="link-price"
                type="number"
                min={0}
                step="0.0001"
                value={price}
                onChange={(event) => setPrice(event.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="link-lead">Délai (jours)</Label>
              <Input
                id="link-lead"
                type="number"
                min={0}
                value={leadTime}
                onChange={(event) => setLeadTime(event.target.value)}
              />
            </div>
            <label className="flex items-end gap-2 pb-2 text-sm">
              <Checkbox checked={primary} onCheckedChange={(checked) => setPrimary(checked === true)} />
              Fournisseur principal
            </label>
          </div>
          {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Annuler
            </Button>
            <Button type="submit" disabled={link.isPending}>
              Associer
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function SupplierDetailPage() {
  const params = useParams();
  const supplierId = Number(params.id);
  const queryClient = useQueryClient();
  const { can } = usePermissions();
  const { formatMoney, formatQuantity } = useMoney();

  const [tab, setTab] = useState<TabId>("infos");
  const [formOpen, setFormOpen] = useState(false);
  const [contactOpen, setContactOpen] = useState(false);
  const [linkOpen, setLinkOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canPurchases = can("purchases:view");
  const canPayments = can("payments:view");

  const supplierQuery = useQuery({
    queryKey: ["supplier", supplierId],
    queryFn: () => api.suppliers.get(supplierId),
    enabled: Number.isFinite(supplierId),
  });

  const ordersQuery = useQuery({
    queryKey: ["supplier", supplierId, "orders"],
    queryFn: () => api.purchasing.orders({ supplier_id: supplierId, page_size: 50 }),
    enabled: Number.isFinite(supplierId) && canPurchases && tab === "commandes",
  });

  const invoicesQuery = useQuery({
    queryKey: ["supplier", supplierId, "invoices"],
    queryFn: () => api.purchasing.invoices({ supplier_id: supplierId, page_size: 50 }),
    enabled: Number.isFinite(supplierId) && canPurchases && tab === "factures",
  });

  const paymentsQuery = useQuery({
    queryKey: ["supplier", supplierId, "payments"],
    queryFn: () => api.purchasing.payments({ supplier_id: supplierId, page_size: 50 }),
    enabled: Number.isFinite(supplierId) && canPayments && tab === "paiements",
  });

  const statementQuery = useQuery({
    queryKey: ["supplier", supplierId, "statement"],
    queryFn: () => api.suppliers.statement(supplierId),
    enabled: Number.isFinite(supplierId) && canPurchases && tab === "releve",
  });

  const agingQuery = useQuery({
    queryKey: ["supplier", supplierId, "aging"],
    queryFn: () => api.suppliers.aging(supplierId),
    enabled: Number.isFinite(supplierId) && canPurchases && tab === "balance",
  });

  const supplier: SupplierDetail | undefined = supplierQuery.data;

  const updateContacts = useMutation({
    mutationFn: (contacts: SupplierDetail["contacts"]) =>
      api.suppliers.update(supplierId, {
        contacts: contacts.map((contact) => ({
          name: contact.name,
          role: contact.role,
          email: contact.email,
          phone: contact.phone,
          mobile: contact.mobile,
          is_primary: contact.is_primary,
          notes: contact.notes,
        })),
      }),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ["supplier", supplierId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Suppression impossible"),
  });

  const unlink = useMutation({
    mutationFn: (linkId: number) => api.suppliers.unlinkProduct(supplierId, linkId),
    onSuccess: () => {
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ["supplier", supplierId] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Désassociation impossible"),
  });

  if (supplierQuery.isLoading) return <Skeleton className="h-96 w-full" />;
  if (supplierQuery.isError || !supplier) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-destructive">Fournisseur introuvable.</p>
        <Button variant="outline" asChild>
          <Link to="/fournisseurs">
            <ArrowLeft className="h-4 w-4" /> Retour à la liste
          </Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="icon" asChild aria-label="Retour à la liste">
              <Link to="/fournisseurs">
                <ArrowLeft className="h-4 w-4" />
              </Link>
            </Button>
            <h1 className="text-2xl font-semibold tracking-tight">{supplier.name}</h1>
            <Badge variant={supplier.is_active ? "default" : "outline"}>
              {supplier.is_active ? "Actif" : "Inactif"}
            </Badge>
          </div>
          <p className="pl-10 text-sm text-muted-foreground">
            <span className="font-mono">{supplier.code}</span> — solde dû {formatMoney(supplier.outstanding_balance)}
          </p>
        </div>
        {can("suppliers:update") && (
          <Button variant="outline" onClick={() => setFormOpen(true)}>
            <Pencil className="h-4 w-4" /> Modifier
          </Button>
        )}
      </div>

      <div className="flex flex-wrap gap-1 rounded-xl border p-1" role="tablist" aria-label="Fiche fournisseur">
        {TABS.filter((item) => item.id !== "releve" && item.id !== "balance" ? true : canPurchases).map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
            className={cn(
              "rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
              tab === item.id ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-muted"
            )}
          >
            {item.label}
          </button>
        ))}
      </div>

      {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

      {tab === "infos" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-xl border p-4">
            <h2 className="mb-2 font-semibold">Coordonnées</h2>
            <InfoRow label="Contact" value={supplier.contact_name ?? "—"} />
            <InfoRow label="Email" value={supplier.email ?? "—"} />
            <InfoRow label="Téléphone" value={supplier.phone ?? "—"} />
            <InfoRow label="Mobile" value={supplier.mobile ?? "—"} />
            <InfoRow label="Adresse" value={supplier.address ?? "—"} />
            <InfoRow label="Ville" value={supplier.city ?? "—"} />
            <InfoRow label="Pays" value={supplier.country ?? "—"} />
            <InfoRow label="NIF" value={supplier.fiscal_id ?? "—"} />
          </div>
          <div className="rounded-xl border p-4">
            <h2 className="mb-2 font-semibold">Conditions commerciales</h2>
            <InfoRow label="Conditions de paiement" value={supplier.payment_terms ?? "—"} />
            <InfoRow label="Délai" value={`${supplier.payment_terms_days} j`} />
            <InfoRow label="Plafond de crédit" value={formatMoney(supplier.credit_limit)} />
            <InfoRow label="Solde dû" value={formatMoney(supplier.outstanding_balance)} />
            <InfoRow label="Devise" value={supplier.currency_code ?? "—"} />
            <InfoRow label="Compte comptable" value={supplier.accounting_account ?? "—"} />
            <InfoRow label="Synchro Sage" value={supplier.sage_sync_status} />
            <InfoRow label="Notes" value={supplier.notes ?? "—"} />
          </div>
        </div>
      )}

      {tab === "contacts" && (
        <div className="space-y-3">
          <div className="flex justify-end">
            {can("suppliers:update") && (
              <Button onClick={() => setContactOpen(true)}>
                <Plus className="h-4 w-4" /> Ajouter un contact
              </Button>
            )}
          </div>
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Nom</TableHead>
                  <TableHead>Fonction</TableHead>
                  <TableHead>Email</TableHead>
                  <TableHead>Téléphone</TableHead>
                  <TableHead>Principal</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {supplier.contacts.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="h-20 text-center text-sm text-muted-foreground">
                      Aucun contact
                    </TableCell>
                  </TableRow>
                ) : (
                  supplier.contacts.map((contact) => (
                    <TableRow key={contact.id}>
                      <TableCell className="font-medium">{contact.name}</TableCell>
                      <TableCell>{contact.role ?? "—"}</TableCell>
                      <TableCell>{contact.email ?? "—"}</TableCell>
                      <TableCell>{contact.phone ?? contact.mobile ?? "—"}</TableCell>
                      <TableCell>{contact.is_primary ? <Badge variant="secondary">Principal</Badge> : "—"}</TableCell>
                      <TableCell className="text-right">
                        {can("suppliers:update") && (
                          <Button
                            variant="ghost"
                            size="icon"
                            className="text-destructive"
                            aria-label={`Supprimer le contact ${contact.name}`}
                            onClick={() =>
                              updateContacts.mutate(supplier.contacts.filter((item) => item.id !== contact.id))
                            }
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        </div>
      )}

      {tab === "articles" && (
        <div className="space-y-3">
          <div className="flex justify-end">
            {can("suppliers:update") && can("products:view") && (
              <Button onClick={() => setLinkOpen(true)}>
                <Plus className="h-4 w-4" /> Associer un article
              </Button>
            )}
          </div>
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Article</TableHead>
                  <TableHead>Référence</TableHead>
                  <TableHead className="text-right">Prix d&apos;achat</TableHead>
                  <TableHead className="text-right">Délai</TableHead>
                  <TableHead className="text-right">Qté min.</TableHead>
                  <TableHead>Principal</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {(supplier.products ?? []).length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="h-20 text-center text-sm text-muted-foreground">
                      Aucun article associé
                    </TableCell>
                  </TableRow>
                ) : (
                  (supplier.products ?? []).map((link) => (
                    <TableRow key={link.id}>
                      <TableCell>
                        <span className="font-medium">{link.product_name}</span>{" "}
                        <span className="font-mono text-xs text-muted-foreground">{link.product_code}</span>
                      </TableCell>
                      <TableCell className="font-mono text-xs">{link.supplier_reference ?? "—"}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(link.purchase_price)}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {link.lead_time_days === null ? "—" : `${link.lead_time_days} j`}
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{formatQuantity(link.min_order_quantity)}</TableCell>
                      <TableCell>{link.is_primary ? <Badge variant="secondary">Principal</Badge> : "—"}</TableCell>
                      <TableCell className="text-right">
                        {can("suppliers:update") && (
                          <Button
                            variant="ghost"
                            size="icon"
                            className="text-destructive"
                            aria-label={`Désassocier ${link.product_name}`}
                            onClick={() => unlink.mutate(link.id)}
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        </div>
      )}

      {tab === "commandes" &&
        (canPurchases ? (
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Code</TableHead>
                  <TableHead>Statut</TableHead>
                  <TableHead>Commandé le</TableHead>
                  <TableHead className="text-right">Montant</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(ordersQuery.data?.items ?? []).length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={4} className="h-20 text-center text-sm text-muted-foreground">
                      Aucun bon de commande
                    </TableCell>
                  </TableRow>
                ) : (
                  (ordersQuery.data?.items ?? []).map((order: PurchaseOrder) => (
                    <TableRow key={order.id}>
                      <TableCell className="font-mono text-xs">{order.code}</TableCell>
                      <TableCell>{ORDER_STATUS[order.status] ?? order.status}</TableCell>
                      <TableCell>{formatDate(order.ordered_at)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(order.total_amount)}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        ) : (
          <p className="rounded-xl border px-4 py-10 text-center text-sm text-muted-foreground">
            Permission <code className="rounded bg-muted px-1">purchases:view</code> requise.
          </p>
        ))}

      {tab === "factures" &&
        (canPurchases ? (
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Code</TableHead>
                  <TableHead>Émission</TableHead>
                  <TableHead>Échéance</TableHead>
                  <TableHead>Statut</TableHead>
                  <TableHead className="text-right">Total</TableHead>
                  <TableHead className="text-right">Payé</TableHead>
                  <TableHead className="text-right">Reste</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(invoicesQuery.data?.items ?? []).length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="h-20 text-center text-sm text-muted-foreground">
                      Aucune facture
                    </TableCell>
                  </TableRow>
                ) : (
                  (invoicesQuery.data?.items ?? []).map((invoice: SupplierInvoice) => (
                    <TableRow key={invoice.id}>
                      <TableCell className="font-mono text-xs">{invoice.code}</TableCell>
                      <TableCell>{formatDate(invoice.issue_date)}</TableCell>
                      <TableCell>{formatDate(invoice.due_date)}</TableCell>
                      <TableCell>{INVOICE_STATUS[invoice.status] ?? invoice.status}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(invoice.total_amount)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(invoice.paid_amount)}</TableCell>
                      <TableCell className="text-right font-medium tabular-nums">
                        {formatMoney(invoice.remaining_amount)}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        ) : (
          <p className="rounded-xl border px-4 py-10 text-center text-sm text-muted-foreground">
            Permission <code className="rounded bg-muted px-1">purchases:view</code> requise.
          </p>
        ))}

      {tab === "paiements" &&
        (canPayments ? (
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Code</TableHead>
                  <TableHead>Date</TableHead>
                  <TableHead>Référence</TableHead>
                  <TableHead className="text-right">Montant</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(paymentsQuery.data?.items ?? []).length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={4} className="h-20 text-center text-sm text-muted-foreground">
                      Aucun paiement
                    </TableCell>
                  </TableRow>
                ) : (
                  (paymentsQuery.data?.items ?? []).map((payment: SupplierPaymentRow) => (
                    <TableRow key={payment.id}>
                      <TableCell className="font-mono text-xs">{payment.code}</TableCell>
                      <TableCell>{formatDate(payment.payment_date)}</TableCell>
                      <TableCell>{payment.reference ?? "—"}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(payment.amount)}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        ) : (
          <p className="rounded-xl border px-4 py-10 text-center text-sm text-muted-foreground">
            Permission <code className="rounded bg-muted px-1">payments:view</code> requise.
          </p>
        ))}

      {tab === "releve" && !canPurchases && (
        <p className="rounded-xl border px-4 py-10 text-center text-sm text-muted-foreground">
          Permission <code className="rounded bg-muted px-1">purchases:view</code> requise.
        </p>
      )}

      {tab === "releve" && canPurchases && (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border p-4">
              <p className="text-xs text-muted-foreground">Total facturé</p>
              <p className="text-lg font-semibold tabular-nums">
                {formatMoney(statementQuery.data?.total_invoiced)}
              </p>
            </div>
            <div className="rounded-xl border p-4">
              <p className="text-xs text-muted-foreground">Total payé</p>
              <p className="text-lg font-semibold tabular-nums">{formatMoney(statementQuery.data?.total_paid)}</p>
            </div>
            <div className="rounded-xl border p-4">
              <p className="text-xs text-muted-foreground">Solde</p>
              <p className="text-lg font-semibold tabular-nums">{formatMoney(statementQuery.data?.balance)}</p>
            </div>
          </div>
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Facture</TableHead>
                  <TableHead>Émission</TableHead>
                  <TableHead>Échéance</TableHead>
                  <TableHead className="text-right">Total</TableHead>
                  <TableHead className="text-right">Reste</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(statementQuery.data?.invoices ?? []).length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={5} className="h-20 text-center text-sm text-muted-foreground">
                      Aucune facture
                    </TableCell>
                  </TableRow>
                ) : (
                  (statementQuery.data?.invoices ?? []).map((invoice) => (
                    <TableRow key={invoice.id}>
                      <TableCell className="font-mono text-xs">{invoice.code}</TableCell>
                      <TableCell>{formatDate(invoice.issue_date)}</TableCell>
                      <TableCell>{formatDate(invoice.due_date)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(invoice.total_amount)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(invoice.remaining_amount)}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        </div>
      )}

      {tab === "balance" && canPurchases &&
        (agingQuery.data ? (
          <AgingTable
            rows={[
              {
                supplier_id: supplier.id,
                supplier_code: supplier.code,
                supplier_name: supplier.name,
                current: agingQuery.data.current,
                "1-30": agingQuery.data.bucket_1_30,
                "31-60": agingQuery.data.bucket_31_60,
                "61-90": agingQuery.data.bucket_61_90,
                "90+": agingQuery.data.bucket_90_plus,
                total: agingQuery.data.total,
              },
            ]}
            totals={agingQuery.data}
            emptyMessage="Aucune dette pour ce fournisseur"
          />
        ) : (
          <Skeleton className="h-40 w-full" />
        ))}

      <SupplierFormDialog open={formOpen} onOpenChange={setFormOpen} supplier={supplier} />
      <ContactDialog
        open={contactOpen}
        onOpenChange={setContactOpen}
        supplierId={supplier.id}
        contacts={supplier.contacts}
      />
      <LinkProductDialog open={linkOpen} onOpenChange={setLinkOpen} supplierId={supplier.id} />
    </div>
  );
}
