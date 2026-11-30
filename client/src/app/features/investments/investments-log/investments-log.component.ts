import { TranslateService } from '@ngx-translate/core';
import { inject, Component, OnInit, ChangeDetectorRef } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { GenericTableComponent, TableColumn } from '@shared/generic-table/generic-table.component';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';
import { InvestmentLogBase as InvestmentLog } from '@investments_models/InvestmentLogBase';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { InvestmentLogService } from '@investments_services/investment-log.service';
import { InvestmentService } from '@investments_services/investment.service';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { MetaService } from '@core_services/meta.service';
import { UtilsService } from '@app/utils/utils.service';
import { withTradeCalculation } from './trade-calculation';

@Component({
  selector: 'app-investments-log',
  imports: [GenericTableComponent],
  templateUrl: './investments-log.component.html',
  styleUrl: './investments-log.component.css'
})
export class InvestmentsLogComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  investmentlogs: InvestmentLog[] = [];
  filterValue = '';
  isLoading = false;
  errorMessage = '';
  formFields: FormFieldConfig[] = [];
  columns: TableColumn<InvestmentLog>[] = [];
  investmentMap: Record<number, string> = {};

  constructor(
    private investmentlogService: InvestmentLogService,
    private investmentService: InvestmentService,
    private metaService: MetaService,
    private utilsService: UtilsService,
    private cdr: ChangeDetectorRef,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading = true;
    forkJoin({
      logs: this.investmentlogService.getAll(),
      meta: this.metaService.getMeta('investment-log'),
      investments: this.investmentService.getAll(),
    }).subscribe({
      next: ({ logs, meta, investments }) => {
        this.investmentlogs = (logs.response as InvestmentLog[]).sort(
          (a, b) => new Date(b.date).getTime() - new Date(a.date).getTime()
        );

        const names = new Map(investments.response.map(i => [i.id, i.description]));
        this.investmentMap = Object.fromEntries(investments.response.map((i: Investment) => [
          i.id, [
            i.parent_investment_id ? names.get(i.parent_investment_id) : null,
            i.description,
            i.isin,
          ].filter(Boolean).join(' · '),
        ]));

        const relationOptions = {
          investment: investments.response.map((i: Investment) => ({ value: i.id as number, label: this.investmentMap[i.id!] })),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions).map(field =>
          field.key === 'action' ? {
            ...field,
            options: field.options?.map(option => option.value === 'deposit'
              ? { ...option, label: 'investments_log.contribution' }
              : option),
          } : field
        );
        const baseCols = this.formFactory.getTableColumnsFromMetadata<InvestmentLog>(this.formFields);
        this.columns = baseCols.map((col) => {
          if (col.key === 'investment_id') return { ...col, formatter: (v: number) => this.investmentMap[v] ?? String(v) };
          if (col.key === 'date') return { ...col, formatter: (v: string) => this.utilsService.formatDateShortStr(v) };
          if (col.key === 'quantity' || col.key === 'price_per_unit' || col.key === 'invested_amount') {
            return {
              ...col,
              formatter: (v: number) => v == null ? '—' : new Intl.NumberFormat(
                this.translate.getCurrentLang() === 'es' ? 'es-ES' : 'en',
                { minimumFractionDigits: col.key === 'quantity' ? 0 : 2, maximumFractionDigits: 8 },
              ).format(v),
            };
          }
          return col;
        });

        this.isLoading = false;
        this.cdr.detectChanges();
      },
      error: () => {
        this.errorMessage = 'crud.load_investment_log';
        this.isLoading = false;
      },
    });
  }

  openDialog(data?: Partial<InvestmentLog>): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data?.id ? 'dialogs.edit_investment_log' : 'dialogs.new_investment_log',
        description: 'investments_log.trade_calculation_hint',
        fields: withTradeCalculation(this.formFields, data),
        initialData: data || { date: new Date() },
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.update(result) : this.create(result);
      }
    });
  }

  edit(investmentlog: InvestmentLog): void {
    this.openDialog(investmentlog);
  }

  add(): void {
    this.openDialog();
  }

  duplicate(investmentlog: InvestmentLog): void {
    const { id: _id, ...copy } = investmentlog as any;
    this.openDialog(copy);
  }

  deleteLog(investmentlog: InvestmentLog): void {
    if (!confirm(this.translate.instant('confirm.delete_investment_log'))) return;
    this.investmentlogService.delete(investmentlog.id!).subscribe({
      next: () => {
        this.investmentlogs = this.investmentlogs.filter(l => l.id !== investmentlog.id);
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  update(investmentlog: InvestmentLog): void {
    this.investmentlogService.update(investmentlog.id!, investmentlog).subscribe({
      next: (response: ApiResponse<InvestmentLog>) => {
        const updated = response.response;
        const index = this.investmentlogs.findIndex((h) => h.id === updated.id);
        if (index !== -1) {
          this.investmentlogs[index] = updated;
          this.investmentlogs = [...this.investmentlogs];
        }
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  create(investmentlog: InvestmentLog): void {
    this.investmentlogService.create(investmentlog).subscribe({
      next: (response: ApiResponse<InvestmentLog>) => {
        this.investmentlogs.push(response.response);
        this.investmentlogs = [...this.investmentlogs];
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  /** Predicate de filtro que busca en TODOS los campos,
   * incluyendo el nombre resuelto del investment. */
  logFilterPredicate = (log: InvestmentLog, filter: string): boolean => {
    const fields = [
      log.id?.toString(),
      log.investment_id?.toString(),
      this.investmentMap[log.investment_id!],
      log.date,
      log.action,
      log.quantity?.toString(),
      log.price_per_unit?.toString(),
      log.current_value?.toString(),
      log.invested_amount?.toString(),
      log.origin,
      log.currency,
      log.note,
    ];
    const lower = filter.toLowerCase();
    return fields.some(f => f && f.toLowerCase().includes(lower));
  };
}
