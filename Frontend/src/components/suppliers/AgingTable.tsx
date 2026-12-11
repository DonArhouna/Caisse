import type { AgingRow } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useMoney } from "@/hooks/use-money";
import { downloadCsv } from "@/lib/csv";

export interface AgingTotals {
  current: number | string;
  bucket_1_30: number | string;
  bucket_31_60: number | string;
  bucket_61_90: number | string;
  bucket_90_plus: number | string;
  total: number | string;
}

const BUCKETS = [
  { key: "current", label: "Non échu" },
  { key: "1-30", label: "1-30 j" },
  { key: "31-60", label: "31-60 j" },
  { key: "61-90", label: "61-90 j" },
  { key: "90+", label: "+90 j" },
] as const;

function exportRows(rows: AgingRow[], totals: AgingTotals) {
  downloadCsv(
    `balance-agee-${new Date().toISOString().slice(0, 10)}.csv`,
    ["Code", "Fournisseur", "Non échu", "1-30", "31-60", "61-90", "+90", "Total"],
    [
      ...rows.map((row) => [
        row.supplier_code,
        row.supplier_name,
        row.current,
        row["1-30"],
        row["31-60"],
        row["61-90"],
        row["90+"],
        row.total,
      ]),
      [
        "",
        "TOTAL",
        totals.current,
        totals.bucket_1_30,
        totals.bucket_31_60,
        totals.bucket_61_90,
        totals.bucket_90_plus,
        totals.total,
      ],
    ]
  );
}

interface AgingTableProps {
  rows: AgingRow[];
  totals: AgingTotals;
  asOf?: string;
  emptyMessage?: string;
}

export function AgingTable({ rows, totals, asOf, emptyMessage = "Aucune dette en cours" }: AgingTableProps) {
  const { formatMoney } = useMoney();

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          {asOf ? `Arrêté au ${new Date(asOf).toLocaleDateString("fr-FR")} — ` : ""}
          {rows.length} fournisseur(s) débiteur(s)
        </p>
        <Button variant="outline" size="sm" onClick={() => exportRows(rows, totals)} disabled={rows.length === 0}>
          Exporter en CSV
        </Button>
      </div>

      <div className="rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Code</TableHead>
              <TableHead>Fournisseur</TableHead>
              {BUCKETS.map((bucket) => (
                <TableHead key={bucket.key} className="text-right">
                  {bucket.label}
                </TableHead>
              ))}
              <TableHead className="text-right">Total</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="h-24 text-center text-sm text-muted-foreground">
                  {emptyMessage}
                </TableCell>
              </TableRow>
            ) : (
              rows.map((row) => (
                <TableRow key={row.supplier_id}>
                  <TableCell className="font-mono text-xs">{row.supplier_code}</TableCell>
                  <TableCell className="font-medium">{row.supplier_name}</TableCell>
                  {BUCKETS.map((bucket) => (
                    <TableCell key={bucket.key} className="text-right tabular-nums">
                      {formatMoney(row[bucket.key])}
                    </TableCell>
                  ))}
                  <TableCell className="text-right font-semibold tabular-nums">{formatMoney(row.total)}</TableCell>
                </TableRow>
              ))
            )}
            <TableRow className="bg-muted/40">
              <TableCell colSpan={2} className="font-semibold">
                Totaux
              </TableCell>
              <TableCell className="text-right font-semibold tabular-nums">{formatMoney(totals.current)}</TableCell>
              <TableCell className="text-right font-semibold tabular-nums">{formatMoney(totals.bucket_1_30)}</TableCell>
              <TableCell className="text-right font-semibold tabular-nums">{formatMoney(totals.bucket_31_60)}</TableCell>
              <TableCell className="text-right font-semibold tabular-nums">{formatMoney(totals.bucket_61_90)}</TableCell>
              <TableCell className="text-right font-semibold tabular-nums">{formatMoney(totals.bucket_90_plus)}</TableCell>
              <TableCell className="text-right font-semibold tabular-nums">{formatMoney(totals.total)}</TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
