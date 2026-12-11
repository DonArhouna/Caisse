import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Download, Upload } from "lucide-react";

import { api, ApiError, type ProductQuery } from "@/api/client";
import type { ImportReport } from "@/api/types";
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
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export function ImportExportDialog({
  open,
  onOpenChange,
  filters,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  filters: ProductQuery;
}) {
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [partial, setPartial] = useState(false);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  const importMutation = useMutation({
    mutationFn: () => {
      if (!file) throw new ApiError(400, "Choisissez un fichier CSV ou Excel");
      return api.products.import(file, partial);
    },
    onSuccess: (data) => {
      setReport(data);
      setError(null);
      if (data.ok || data.created + data.updated > 0) {
        queryClient.invalidateQueries({ queryKey: ["products"] });
      }
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Import impossible"),
  });

  const exportFile = async (kind: "csv" | "xlsx") => {
    setError(null);
    try {
      if (kind === "csv") await api.products.exportCsv(filters);
      else await api.products.exportXlsx(filters);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Export impossible");
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Importer / exporter le catalogue</DialogTitle>
          <DialogDescription>
            CSV (séparateur « ; ») ou Excel. L&apos;import est transactionnel : aucune ligne n&apos;est écrite si une
            ligne est invalide.
          </DialogDescription>
        </DialogHeader>

        {error && <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}

        <div className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="import-file">Fichier à importer</Label>
            <Input
              id="import-file"
              type="file"
              accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setReport(null);
              }}
            />
            <label className="flex items-center gap-2 text-sm text-muted-foreground">
              <Checkbox checked={partial} onCheckedChange={(checked) => setPartial(checked === true)} />
              Importer uniquement les lignes valides
            </label>
          </div>

          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={() => importMutation.mutate()} disabled={!file || importMutation.isPending}>
              <Upload className="h-4 w-4" /> Importer
            </Button>
            <Button type="button" variant="outline" onClick={() => exportFile("csv")}>
              <Download className="h-4 w-4" /> Export CSV
            </Button>
            <Button type="button" variant="outline" onClick={() => exportFile("xlsx")}>
              <Download className="h-4 w-4" /> Export Excel
            </Button>
          </div>

          {report && (
            <div className="space-y-3">
              <div
                className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${
                  report.ok ? "bg-primary/10 text-primary" : "bg-destructive/10 text-destructive"
                }`}
              >
                {report.ok ? <CheckCircle2 className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
                {report.created} créé(s), {report.updated} mis à jour, {report.errors.length} erreur(s).
              </div>

              {report.errors.length > 0 && (
                <div className="max-h-64 overflow-y-auto rounded-lg border">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Ligne</TableHead>
                        <TableHead>Champ</TableHead>
                        <TableHead>Message</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {report.errors.map((issue, index) => (
                        <TableRow key={`${issue.line}-${issue.field}-${index}`}>
                          <TableCell className="text-xs">{issue.line}</TableCell>
                          <TableCell className="font-mono text-xs">{issue.field}</TableCell>
                          <TableCell className="text-xs">{issue.message}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Fermer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
