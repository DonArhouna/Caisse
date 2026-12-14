import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, HandCoins, Pencil } from "lucide-react";

import { api } from "@/api/client";
import type { Customer } from "@/api/types";
import { CustomerFormDialog } from "@/components/customers/CustomerFormDialog";
import { PaymentDialog } from "@/components/customers/PaymentDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useMoney } from "@/hooks/use-money";
import { usePermissions } from "@/hooks/use-permissions";
import { toNumber } from "@/lib/money";
import { cn } from "@/lib/utils";

const TABS = [
  { id: "infos", label: "Infos" },
  { id: "contacts", label: "Contacts" },
  { id: "factures", label: "Factures", needsBalances: true },
  { id: "paiements", label: "Paiements", needsBalances: true },
  { id: "releve", label: "Relevé", needsBalances: true },
  { id: "balance", label: "Balance âgée", needsBalances: true },
] as const;

type TabId = (typeof TABS)[number]["id"];

const TYPE_LABELS: Record<string, string> = {
  individual: "Particulier",
  company: "Entreprise",
  government: "Administration",
};

const INVOICE_STATUS: Record<string, string> = {
  draft: "Brouillon",
  issued: "Émise",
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

export function CustomerDetailPage() {
  const params = useParams();
  const customerId = Number(params.id);
  const { can } = usePermissions();
  const { formatMoney } = useMoney();

  const [tab, setTab] = useState<TabId>("infos");
  const [formOpen, setFormOpen] = useState(false);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const canBalances = can("customers:view_balances");
  const canUpdate = can("customers:update");

  const customerQuery = useQuery({
    queryKey: ["customer", customerId],
    queryFn: () => api.customers.get(customerId),
    enabled: Number.isFinite(customerId),
  });

  const invoicesQuery = useQuery({
    queryKey: ["customer", customerId, "invoices"],
    queryFn: () => api.customers.invoices(customerId),
    enabled:
      Number.isFinite(customerId) && canBalances && (tab === "factures" || (paymentOpen && canUpdate)),
  });

  const paymentsQuery = useQuery({
    queryKey: ["customer", customerId, "payments"],
    queryFn: () => api.customers.payments(customerId),
    enabled: Number.isFinite(customerId) && tab === "paiements" && canBalances,
  });

  const statementQuery = useQuery({
    queryKey: ["customer", customerId, "statement", dateFrom, dateTo],
    queryFn: () => api.customers.statement(customerId, dateFrom || null, dateTo || null),
    enabled: Number.isFinite(customerId) && tab === "releve" && canBalances,
  });

  const agingQuery = useQuery({
    queryKey: ["customer", customerId, "aging"],
    queryFn: () => api.customers.aging(customerId),
    enabled: Number.isFinite(customerId) && tab === "balance" && canBalances,
  });

  const customer: Customer | undefined = customerQuery.data;

  const formatBalance = (value: Customer["balance"] | string | number | null | undefined) => {
    const amount = toNumber(value);
    return amount === null || amount === 0 ? "—" : formatMoney(value);
  };

  if (customerQuery.isLoading) return <Skeleton className="h-96 w-full" />;
  if (customerQuery.isError || !customer) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-destructive">Client introuvable.</p>
        <Button variant="outline" asChild>
          <Link to="/clients">
            <ArrowLeft className="h-4 w-4" /> Retour à la liste
          </Link>
        </Button>
      </div>
    );
  }

  const visibleTabs = TABS.filter((item) => !("needsBalances" in item && item.needsBalances) || canBalances);

  return (
    <div className="space-y-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="icon" asChild aria-label="Retour à la liste">
              <Link to="/clients">
                <ArrowLeft className="h-4 w-4" />
              </Link>
            </Button>
            <h1 className="text-2xl font-semibold tracking-tight">{customer.name}</h1>
            <Badge variant={customer.is_active ? "default" : "outline"}>
              {customer.is_active ? "Actif" : "Inactif"}
            </Badge>
            {customer.is_passage && <Badge variant="secondary">Client de passage</Badge>}
          </div>
          <p className="pl-10 text-sm text-muted-foreground">
            <span className="font-mono">{customer.code}</span> — {TYPE_LABELS[customer.type] ?? customer.type}
            {canBalances && <> · solde {formatBalance(customer.balance)}</>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canUpdate && !customer.is_passage && (
            <Button variant="outline" onClick={() => setFormOpen(true)}>
              <Pencil className="h-4 w-4" /> Modifier
            </Button>
          )}
          {canUpdate && canBalances && !customer.is_passage && (
            <Button onClick={() => setPaymentOpen(true)}>
              <HandCoins className="h-4 w-4" /> Encaisser
            </Button>
          )}
        </div>
      </div>

      {customer.is_passage && (
        <p className="rounded-lg border bg-muted/40 px-3 py-2 text-sm text-muted-foreground">
          Le client de passage est protégé : il ne peut pas être modifié ni supprimé.
        </p>
      )}

      <div className="flex flex-wrap gap-1 rounded-xl border p-1" role="tablist" aria-label="Fiche client">
        {visibleTabs.map((item) => (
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

      {tab === "infos" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-xl border p-4">
            <h2 className="mb-2 font-semibold">Coordonnées</h2>
            <InfoRow label="Contact" value={customer.contact_name ?? "—"} />
            <InfoRow label="Email" value={customer.email ?? "—"} />
            <InfoRow label="Téléphone" value={customer.phone ?? "—"} />
            <InfoRow label="Mobile" value={customer.mobile ?? "—"} />
            <InfoRow label="Adresse" value={customer.address ?? "—"} />
            <InfoRow label="Ville" value={customer.city ?? "—"} />
            <InfoRow label="Pays" value={customer.country ?? "—"} />
            <InfoRow label="NIF" value={customer.fiscal_id ?? "—"} />
            <InfoRow label="RCCM" value={customer.rccm ?? "—"} />
          </div>
          <div className="rounded-xl border p-4">
            <h2 className="mb-2 font-semibold">Conditions commerciales</h2>
            <InfoRow label="Type" value={TYPE_LABELS[customer.type] ?? customer.type} />
            <InfoRow label="Conditions de paiement" value={customer.payment_terms ?? "—"} />
            <InfoRow label="Délai" value={`${customer.payment_terms_days} j`} />
            <InfoRow label="Plafond de crédit" value={canBalances ? formatMoney(customer.credit_limit) : "—"} />
            {canBalances && <InfoRow label="Solde dû" value={formatBalance(customer.balance)} />}
            <InfoRow label="Notes" value={customer.notes ?? "—"} />
          </div>
        </div>
      )}

      {tab === "contacts" && (
        <div className="space-y-3">
          <div className="flex justify-end">
            {canUpdate && !customer.is_passage && (
              <Button variant="outline" onClick={() => setFormOpen(true)}>
                <Pencil className="h-4 w-4" /> Modifier les contacts
              </Button>
            )}
          </div>
          <div className="rounded-xl border p-4">
            <InfoRow label="Contact principal" value={customer.contact_name ?? "—"} />
            <InfoRow label="Email" value={customer.email ?? "—"} />
            <InfoRow label="Téléphone" value={customer.phone ?? "—"} />
            <InfoRow label="Mobile" value={customer.mobile ?? "—"} />
            <InfoRow label="Adresse" value={customer.address ?? "—"} />
          </div>
        </div>
      )}

      {tab === "factures" && (
        <div className="rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Facture</TableHead>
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
                (invoicesQuery.data?.items ?? []).map((invoice) => (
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
      )}

      {tab === "paiements" && (
        <div className="rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Date</TableHead>
                <TableHead>Facture</TableHead>
                <TableHead>Référence</TableHead>
                <TableHead>Notes</TableHead>
                <TableHead className="text-right">Montant</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(paymentsQuery.data?.items ?? []).length === 0 ? (
                <TableRow>
                  <TableCell colSpan={5} className="h-20 text-center text-sm text-muted-foreground">
                    Aucun paiement
                  </TableCell>
                </TableRow>
              ) : (
                (paymentsQuery.data?.items ?? []).map((payment) => (
                  <TableRow key={payment.id}>
                    <TableCell>{formatDate(payment.payment_date)}</TableCell>
                    <TableCell className="font-mono text-xs">{payment.invoice_code}</TableCell>
                    <TableCell>{payment.reference ?? "—"}</TableCell>
                    <TableCell className="text-xs text-muted-foreground">{payment.notes ?? "—"}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatMoney(payment.amount)}</TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </div>
      )}

      {tab === "releve" && canBalances && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-end gap-3">
            <div className="space-y-1">
              <Label htmlFor="statement-from">Du</Label>
              <Input
                id="statement-from"
                type="date"
                value={dateFrom}
                onChange={(event) => setDateFrom(event.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="statement-to">Au</Label>
              <Input
                id="statement-to"
                type="date"
                value={dateTo}
                onChange={(event) => setDateTo(event.target.value)}
              />
            </div>
          </div>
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
              <p className="text-lg font-semibold tabular-nums">{formatBalance(statementQuery.data?.balance)}</p>
            </div>
          </div>
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Date</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Référence</TableHead>
                  <TableHead className="text-right">Débit</TableHead>
                  <TableHead className="text-right">Crédit</TableHead>
                  <TableHead className="text-right">Solde</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(statementQuery.data?.entries ?? []).length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="h-20 text-center text-sm text-muted-foreground">
                      Aucun mouvement sur la période
                    </TableCell>
                  </TableRow>
                ) : (
                  (statementQuery.data?.entries ?? []).map((entry, index) => (
                    <TableRow key={`${entry.type}-${entry.reference}-${index}`}>
                      <TableCell>{formatDate(entry.date)}</TableCell>
                      <TableCell>
                        {entry.type === "invoice" ? "Facture" : entry.type === "payment" ? "Paiement" : "Avoir"}
                      </TableCell>
                      <TableCell className="font-mono text-xs">{entry.reference}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(entry.debit)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatMoney(entry.credit)}</TableCell>
                      <TableCell className="text-right font-medium tabular-nums">
                        {formatBalance(entry.balance)}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>
        </div>
      )}

      {tab === "balance" && canBalances && (
        <div className="rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Non échu</TableHead>
                <TableHead className="text-right">1-30 j</TableHead>
                <TableHead className="text-right">31-60 j</TableHead>
                <TableHead className="text-right">61-90 j</TableHead>
                <TableHead className="text-right">+90 j</TableHead>
                <TableHead className="text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {agingQuery.data ? (
                <TableRow>
                  <TableCell className="tabular-nums">{formatBalance(agingQuery.data.current)}</TableCell>
                  <TableCell className="text-right tabular-nums">{formatBalance(agingQuery.data.bucket_1_30)}</TableCell>
                  <TableCell className="text-right tabular-nums">{formatBalance(agingQuery.data.bucket_31_60)}</TableCell>
                  <TableCell className="text-right tabular-nums">{formatBalance(agingQuery.data.bucket_61_90)}</TableCell>
                  <TableCell className="text-right tabular-nums">{formatBalance(agingQuery.data.bucket_90_plus)}</TableCell>
                  <TableCell className="text-right font-semibold tabular-nums">
                    {formatBalance(agingQuery.data.total)}
                  </TableCell>
                </TableRow>
              ) : (
                <TableRow>
                  <TableCell colSpan={6} className="h-20">
                    <Skeleton className="h-6 w-full" />
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      )}

      <CustomerFormDialog open={formOpen} onOpenChange={setFormOpen} customer={customer} />
      <PaymentDialog
        open={paymentOpen}
        onOpenChange={setPaymentOpen}
        customerId={customer.id}
        customerName={customer.name}
        invoices={invoicesQuery.data?.items ?? []}
      />
    </div>
  );
}
