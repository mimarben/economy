import { inject, Component, ChangeDetectionStrategy, OnInit, signal } from '@angular/core';
import type { GetRowHeight, IsFullWidthRow } from 'ag-grid-community';
import { MatDialog } from '@angular/material/dialog';
import { TranslateService } from '@ngx-translate/core';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn, DataTableTreeConfig } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { InvestmentService } from '@investments_services/investment.service';
import { AccountService } from '@finance_services/account.service';
import { InvestmentCategoryService } from '@investments_services/investment-category.service';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { InvestmentCategoryBase as InvestmentCategory } from '@investments_models/InvestmentCategoryBase';
import { MetaService } from '@core_services/meta.service';
import { UtilsService } from '@app/utils/utils.service';
import { InstrumentService } from '@investments_services/instrument.service';
import { InvestmentInstrumentService } from '@investments_services/investment-instrument.service';
import { PositionService } from '@investments_services/position.service';
import { Instrument, InstrumentOption, toInstrumentOption } from '@investments_models/Instrument';
import { InvestmentInstrument } from '@investments_models/InvestmentInstrument';
import { InvestmentInstrumentDialogComponent } from './investment-instrument-dialog.component';
import {
  InvestmentInstrumentDetailRow,
  InvestmentInstrumentDetailRendererComponent,
} from './investment-instrument-detail-renderer.component';

function isInstrumentDetailRow(row: Investment | undefined): row is InvestmentInstrumentDetailRow {
  return row !== undefined && '_investmentDetail' in row && row._investmentDetail === true;
}

type InvestmentTreeRow = Investment & {
  investment_id?: number;
  isin?: string | null;
  ticker?: string | null;
  market?: string | null;
  units?: number;
  price_per_unit?: number | null;
  total?: number | null;
  percentage?: number | null;
  market_price?: number | null;
  market_total?: number | null;
  market_percentage?: number | null;
  instrument_price?: number | null;
  instrument_total?: number | null;
  instrument_percentage?: number | null;
};

@Component({
  selector: 'app-investments',
  standalone: true,
  imports: [DataTableComponent],
  templateUrl: './investments.component.html',
  styleUrl: './investments.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class InvestmentsComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  readonly investments = signal<Investment[]>([]);
  readonly rootInvestments = signal<InvestmentTreeRow[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];

  readonly expanded = signal<number | null>(null);
  readonly instrumentsByInvestment = signal<Record<number, InvestmentInstrument[]>>({});
  readonly detailRow = (investment: Investment): InvestmentInstrumentDetailRow | null => {
    const id = investment.id;
    if (id == null || this.expanded() !== id) {
      return null;
    }
    return {
      ...investment,
      _investmentDetail: true,
      _parentInvestment: investment,
      _instruments: this.getInstruments(id),
    };
  };
  readonly fullWidthCellRenderer = InvestmentInstrumentDetailRendererComponent;
  readonly fullWidthCellRendererParams = {
    addInstrument: (investment: Investment) => this.addInstrument(investment),
    editInstrument: (investment: Investment, instrument: InvestmentInstrument) =>
      this.editInstrument(investment, instrument),
    deleteInstrument: (investmentId: number, instrumentId: number) =>
      this.deleteInstrument(investmentId, instrumentId),
    availableInstrumentCount: (investmentId: number) =>
      this.availableInstrumentOptions(investmentId).length,
    getInstrumentName: (instrument: InvestmentInstrument) => this.getInstrumentName(instrument),
    getInstrumentIdentifiers: (instrument: InvestmentInstrument) =>
      this.getInstrumentIdentifiers(instrument),
    formatCurrency: (value: number | null | undefined, currency?: string) =>
      this.formatCurrency(value, currency),
  };
  readonly isFullWidthRow: IsFullWidthRow<Investment> = params =>
    isInstrumentDetailRow(params.rowNode.data);
  readonly getRowHeight: GetRowHeight<Investment> = params => {
    const row = params.data;
    return isInstrumentDetailRow(row)
      ? 196 + row._instruments.length * 48
      : undefined;
  };

  readonly columns = signal<DataTableColumn<InvestmentTreeRow>[]>([]);
  /** Instrument name displayed next to description for expandable rows */
  readonly expandFormatter = (value: unknown) => `▶ ${value}`;
  accountMap: Record<number, string> = {};
  categoryMap: Record<number, string> = {};
  instrumentMap: Record<number, Instrument> = {};

  readonly childrenOf = (row: InvestmentTreeRow): InvestmentTreeRow[] =>
    this.membersByParent.get(row.id as number) ?? [];

  readonly treeConfig: DataTableTreeConfig<InvestmentTreeRow> = {
    getId: row => this.isInstrumentRow(row)
      ? `instrument:${row.id ?? `${row.investment_id}:${row.instrument_id ?? row.isin ?? row.ticker ?? row.units}`}`
      : `investment:${row.id}`,
    getChildren: row => this.isInstrumentRow(row)
      ? []
      : [
        ...this.childrenOf(row),
        ...this.getInstruments(row.id as number) as unknown as InvestmentTreeRow[],
      ],
    rowFields: row => {
      if (!this.isInstrumentRow(row)) {
        return row as unknown as Readonly<Record<string, unknown>>;
      }
      const instrument = row as unknown as InvestmentInstrument;
      const parent = this.investments().find(investment => investment.id === row.investment_id);
      return {
        ...(row as unknown as Readonly<Record<string, unknown>>),
        description: this.getInstrumentName(instrument),
        currency: parent?.currency ?? 'EUR',
        units: row.units,
        instrument_price: instrument.market_price ?? instrument.price_per_unit,
        instrument_total: instrument.market_total ?? instrument.total,
        instrument_percentage: instrument.market_percentage ?? instrument.percentage,
      };
    },
  };

  isInstrumentRow(row: InvestmentTreeRow): boolean {
    return !Object.prototype.hasOwnProperty.call(row, 'description') &&
      row.investment_id != null && row.units !== undefined;
  }

  private membersByParent = new Map<number, Investment[]>();

  constructor(
    private investmentService: InvestmentService,
    private accountService: AccountService,
    private investmentCategoryService: InvestmentCategoryService,
    private metaService: MetaService,
    private utilsService: UtilsService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private instrumentService: InstrumentService,
    private instrumentLegService: InvestmentInstrumentService,
    private positionService: PositionService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      investments: this.investmentService.getAll(),
      meta: this.metaService.getMeta('investment'),
      accounts: this.accountService.getAll(),
      categories: this.investmentCategoryService.getAll(),
      instruments: this.instrumentService.getAll(),
      positions: this.positionService.list(),
    }).subscribe({
      next: ({ investments, meta, accounts, categories, instruments, positions }) => {
        this.accountMap = Object.fromEntries(
          accounts.response.map((a: Account) => [a.id as number, a.name])
        );
        this.categoryMap = Object.fromEntries(
          categories.response.map((c: InvestmentCategory) => [c.id as number, c.name])
        );
        this.instrumentMap = Object.fromEntries(
          instruments.response.map((i: Instrument) => [i.id as number, i])
        );

        const relationOptions = {
          account: accounts.response.map((a: Account) => ({ value: a.id as number, label: a.name })),
          'investment-category': categories.response.map((c: InvestmentCategory) => ({ value: c.id as number, label: c.name })),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);
        const baseCols = this.buildColumns(this.formFields);
        this.columns.set([...baseCols.map((col) => {
          if (col.field === 'account_id') return {
            ...col,
            formatter: (value: unknown) => value == null || value === ''
              ? ''
              : this.accountMap[value as number] ?? String(value),
          };
          if (col.field === 'category_id') return {
            ...col,
            formatter: (value: unknown) => value == null || value === ''
              ? ''
              : this.categoryMap[value as number] ?? String(value),
          };
          if (col.field === 'description') return {
            ...col,
            formatter: (value: unknown) => value == null || value === '' ? '' : String(value),
          };
          if (col.field === 'date') return {
            ...col,
            formatter: (value: unknown) => value == null || value === ''
              ? ''
              : this.utilsService.formatDateLong(value as string),
          };
          return col;
        }), {
          field: 'net_contributed',
          header: 'investments_dashboard.col.contributed',
          type: 'amount',
          currencyField: 'currency',
          footer: 'none',
        }, {
          field: 'current_value',
          header: 'investments_dashboard.col.current_value',
          type: 'amount',
          currencyField: 'currency',
          footer: 'none',
        }, {
          field: 'total_pl',
          header: 'investments_dashboard.col.profit_loss',
          type: 'amount',
          currencyField: 'currency',
          tone: 'auto',
          footer: 'none',
        }, {
          field: 'units',
          header: 'investments_instrument.units',
          type: 'text',
          footer: 'none',
        }, {
          field: 'instrument_price',
          header: 'investments_instrument.price',
          type: 'amount',
          currencyField: 'currency',
          footer: 'none',
        }, {
          field: 'instrument_total',
          header: 'investments_instrument.total',
          type: 'amount',
          currencyField: 'currency',
          footer: 'none',
        }, {
          field: 'instrument_percentage',
          header: 'investments_instrument.pct',
          type: 'percentage',
          footer: 'none',
        }]);

        const positionMap = new Map(
          positions.response.positions.map(position => [position.investment_id, position]),
        );
        this.setInvestments(investments.response.map(investment => ({
          ...investment,
          net_contributed: positionMap.get(investment.id as number)?.net_contributed,
          current_value: positionMap.get(investment.id as number)?.value,
          total_pl: positionMap.get(investment.id as number)?.total_pl,
        })));
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_investments');
        this.isLoading.set(false);
      },
    });
  }

  private setInvestments(investments: Investment[]): void {
    const sorted = [...investments].sort(
      (a, b) => new Date(b.date ?? '').getTime() - new Date(a.date ?? '').getTime()
    );
    this.investments.set(sorted);

    const members = new Map<number, Investment[]>();
    for (const investment of sorted) {
      const parentId = investment.parent_investment_id;
      if (parentId == null) continue;
      const siblings = members.get(parentId) ?? [];
      siblings.push(investment);
      members.set(parentId, siblings);
    }
    this.membersByParent = members;
    this.rootInvestments.set(sorted.filter(i => i.parent_investment_id == null));

    // Load instruments for every investment so they can be shown as tree children.
    this.loadAllInstruments(sorted.map(i => i.id as number));
  }

  private loadAllInstruments(ids: number[]): void {
    if (!ids.length) return;
    const result: Record<number, InvestmentInstrument[]> = {};
    let pending = ids.length;
    for (const id of ids) {
      this.instrumentLegService.getByInvestment(id).subscribe({
        next: (res: any) => {
          result[id] = (res.response ?? res) as InvestmentInstrument[];
          if (!--pending) this.instrumentsByInvestment.set({ ...this.instrumentsByInvestment(), ...result });
        },
        error: (error) => {
          this.toastService.showError(error);
          result[id] = [];
          if (!--pending) this.instrumentsByInvestment.set({ ...this.instrumentsByInvestment(), ...result });
        },
      });
    }
  }

  toggleDetails(investment: Investment): void {
    const id = investment.id as number;
    this.expanded.set(this.expanded() === id ? null : id);
  }

  getInstruments(investmentId: number): InvestmentInstrument[] {
    return this.instrumentsByInvestment()[investmentId] ?? [];
  }

  availableInstrumentOptions(investmentId: number, existing?: InvestmentInstrument): InstrumentOption[] {
    return this.availableInstruments(investmentId, existing).map(toInstrumentOption);
  }

  availableInstruments(investmentId: number, existing?: InvestmentInstrument): Instrument[] {
    const unavailableIds = new Set(
      this.getInstruments(investmentId)
        .map(instrument => instrument.instrument_id)
        .filter((id): id is number => id != null),
    );
    if (existing?.instrument_id != null) unavailableIds.delete(existing.instrument_id);

    return Object.values(this.instrumentMap)
      .filter((instrument): instrument is Instrument & { id: number } =>
        instrument.id != null && !unavailableIds.has(instrument.id),
      );
  }

  getCatalogInstrument(investmentInstrument: InvestmentInstrument): Instrument | undefined {
    const instrumentId = investmentInstrument.instrument_id;
    return instrumentId == null ? undefined : this.instrumentMap[instrumentId];
  }

  /** Catalogue name of a leg; rows without a catalogue link fall back to their own identifiers. */
  getInstrumentName(investmentInstrument: InvestmentInstrument): string {
    const catalog = this.getCatalogInstrument(investmentInstrument);
    if (catalog) return catalog.name;
    if (investmentInstrument.instrument_id != null) return '—';
    return investmentInstrument.ticker || investmentInstrument.isin || '—';
  }

  /** "ISIN · ticker · market" shown under the name; empty when nothing is known. */
  getInstrumentIdentifiers(investmentInstrument: InvestmentInstrument): string {
    const catalog = this.getCatalogInstrument(investmentInstrument);
    const legacy = investmentInstrument.instrument_id == null;
    return [
      catalog?.isin ?? (legacy ? investmentInstrument.isin : null),
      catalog?.ticker ?? (legacy ? investmentInstrument.ticker : null),
      catalog?.exchange ?? (legacy ? investmentInstrument.market : null),
    ].filter((part): part is string => !!part).join(' · ');
  }

  addInstrument(investment: Investment): void {
    this.openInstrumentDialog(investment);
  }

  editInstrument(investment: Investment, instrument: InvestmentInstrument): void {
    this.openInstrumentDialog(investment, instrument);
  }

  deleteInstrument(investmentId: number, instrumentId: number): void {
    if (!confirm(this.translate.instant('confirm.delete_instrument'))) return;
    this.instrumentLegService.delete(instrumentId).subscribe({
      next: () => {
        const map = { ...this.instrumentsByInvestment() };
        map[investmentId] = (map[investmentId] ?? []).filter(i => i.id !== instrumentId);
        this.instrumentsByInvestment.set(map);
      },
      error: (err) => this.toastService.showError(err),
    });
  }

  private openInstrumentDialog(investment: Investment, existing?: InvestmentInstrument): void {
    const dialogRef = this.dialog.open(InvestmentInstrumentDialogComponent, {
      width: 'min(760px, calc(100vw - 32px))',
      maxWidth: '760px',
      data: {
        title: existing ? 'dialogs.edit_investment_instrument' : 'dialogs.new_investment_instrument',
        action: existing ? 'common.save' : 'investments_instrument.add',
        instruments: [...this.availableInstruments(investment.id!, existing)]
          .sort((left, right) => left.name.localeCompare(right.name)),
        selectedInstrumentId: existing?.instrument_id ?? null,
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (!result) return;
      result.investment_id = investment.id;
      const obs = existing
        ? this.instrumentLegService.update(existing.id!, result)
        : this.instrumentLegService.create(investment.id!, result);
      obs.subscribe({
        next: () => {
          this.instrumentLegService.getByInvestment(investment.id!).subscribe({
            next: (res: any) => {
              const map = { ...this.instrumentsByInvestment() };
              map[investment.id!] = (res.response ?? res) as InvestmentInstrument[];
              this.instrumentsByInvestment.set(map);
            },
          });
        },
        error: (err) => this.toastService.showError(err),
      });
    });
  }

  editInvestment(investment: Investment): void {
    this.openDialog(investment);
  }

  addInvestment(): void {
    this.openDialog();
  }

  duplicateInvestment(investment: Investment): void {
    const { id: _id, ...copy } = investment as any;
    this.openDialog(copy);
  }

  deleteInvestment(investment: Investment): void {
    if (!confirm(this.translate.instant('confirm.delete_investment', { name: investment.description }))) return;
    this.investmentService.delete(investment.id!).subscribe({
      next: () => {
        this.setInvestments(this.investments().filter(i => i.id !== investment.id));
      },
      error: (err) => this.toastService.showError(err),
    });
  }

  openDialog(data?: Partial<Investment>): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data?.id ? 'dialogs.edit_investment' : 'dialogs.new_investment',
        fields: this.formFields,
        initialData: data || { date: new Date() },
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateInvestment(result) : this.createInvestment(result);
      }
    });
  }

  updateInvestment(investment: Investment): void {
    this.investmentService.update(investment.id!, investment).subscribe({
      next: (response: ApiResponse<Investment>) => {
        const updated = response.response;
        this.setInvestments(this.investments().map(i => i.id === updated.id ? updated : i));
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => this.toastService.showError(err),
    });
  }

  createInvestment(investment: Investment): void {
    this.investmentService.create(investment).subscribe({
      next: (response: ApiResponse<Investment>) => {
        this.setInvestments([...this.investments(), response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => this.toastService.showError(err),
    });
  }

  formatCurrency(value: number | null | undefined, currency: string = 'EUR'): string {
    if (value == null) return '—';
    if (['BTC', 'ETH', 'USDC', 'DOGE', 'LTC', 'XRP', 'XLM', 'ADA', 'DOT', 'SOL', 'SHIB', 'TRX'].includes(currency)) {
      return `${value.toFixed(8).replace(/0+$/, '').replace(/\.$/, '')} ${currency}`;
    }
    return `${value.toFixed(2)} €`;
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<InvestmentTreeRow>[] {
    return fields.map(field => ({
      field: field.key,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
    })) as DataTableColumn<InvestmentTreeRow>[];
  }

  private columnType(field: FormFieldConfig): DataTableColumn<InvestmentTreeRow>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}
