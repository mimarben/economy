import { computed, inject, Component, ChangeDetectionStrategy, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { DataTableCellDirective } from '@shared/data-table/data-table-cell.directive';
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

type InvestmentTreeRowKind = 'investment' | 'instrument-group' | 'instrument' | 'empty';

interface InvestmentTreeRow extends Investment {
  _treeKind: InvestmentTreeRowKind;
  _treeDepth: number;
  _treeCanExpand: boolean;
  _treeParent: Investment;
  _treeInstrument?: InvestmentInstrument;
  _treeEmptyMessage?: string;
  _treeActions: string;
}

@Component({
  selector: 'app-investments',
  standalone: true,
  imports: [
    DataTableComponent,
    DataTableCellDirective,
    MatButtonModule,
    MatIconModule,
    MatTooltipModule,
    TranslateModule,
  ],
  templateUrl: './investments.component.html',
  styleUrl: './investments.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class InvestmentsComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  readonly investments = signal<Investment[]>([]);
  readonly rootInvestments = signal<Investment[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];

  readonly expandedInvestments = signal<ReadonlySet<number>>(new Set());
  readonly instrumentsByInvestment = signal<Record<number, InvestmentInstrument[]>>({});
  readonly treeRows = computed(() => {
    const rows: InvestmentTreeRow[] = [];
    for (const investment of this.rootInvestments()) {
      this.appendTreeRows(investment, 0, rows);
    }
    return rows;
  });
  readonly columns = signal<DataTableColumn<InvestmentTreeRow>[]>([]);
  accountMap: Record<number, string> = {};
  categoryMap: Record<number, string> = {};
  instrumentMap: Record<number, Instrument> = {};

  readonly childrenOf = (row: Investment): Investment[] =>
    this.membersByParent.get(row.id as number) ?? [];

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
        this.columns.set([...baseCols.map(col => {
          if (col.field === 'account_id') {
            return {
              ...col,
              formatter: (value: unknown, row: InvestmentTreeRow) =>
                row._treeKind === 'investment'
                  ? this.accountMap[value as number] ?? String(value ?? '')
                  : '',
            };
          }
          if (col.field === 'category_id') {
            return {
              ...col,
              formatter: (value: unknown, row: InvestmentTreeRow) =>
                row._treeKind === 'investment'
                  ? this.categoryMap[value as number] ?? String(value ?? '')
                  : '',
            };
          }
          if (col.field === 'date') {
            return {
              ...col,
              type: 'text' as const,
              sortable: false,
              formatter: (value: unknown, row: InvestmentTreeRow) =>
                row._treeKind === 'investment' && value
                  ? this.utilsService.formatDateLong(value as string)
                  : '',
            };
          }
          if (col.field === 'description') {
            return { ...col, autoHeight: true, wrapText: true };
          }
          return {
            ...col,
            formatter: (value: unknown, row: InvestmentTreeRow) =>
              row._treeKind === 'investment' ? String(value ?? '') : '',
          };
        }), {
          field: 'net_contributed',
          header: 'investments_dashboard.col.contributed',
          type: 'amount' as const,
          currencyField: 'currency',
          footer: 'none',
        }, {
          field: 'current_value',
          header: 'investments_dashboard.col.current_value',
          type: 'amount' as const,
          currencyField: 'currency',
          footer: 'none',
        }, {
          field: 'total_pl',
          header: 'investments_dashboard.col.profit_loss',
          type: 'amount' as const,
          currencyField: 'currency',
          tone: 'auto',
          footer: 'none',
        }, {
          field: '_treeActions',
          header: 'common.actions',
          type: 'text' as const,
          sortable: false,
          filterable: false,
          minWidth: '10rem',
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

    // Load instruments for all root investments
    this.loadAllInstruments(sorted.filter(i => i.parent_investment_id == null).map(i => i.id as number));
  }

  private appendTreeRows(
    investment: Investment,
    depth: number,
    rows: InvestmentTreeRow[],
  ): void {
    const id = investment.id;
    const children = this.childrenOf(investment);
    const isRoot = investment.parent_investment_id == null;
    const isExpanded = id != null && this.expandedInvestments().has(id);
    rows.push({
      ...investment,
      _treeKind: 'investment',
      _treeDepth: depth,
      _treeCanExpand: id != null && (isRoot || children.length > 0),
      _treeParent: investment,
      _treeActions: '',
    });

    if (!isExpanded) {
      return;
    }

    for (const child of children) {
      this.appendTreeRows(child, depth + 1, rows);
    }

    if (!isRoot || id == null) {
      return;
    }

    rows.push({
      ...investment,
      description: '',
      current_value: undefined,
      net_contributed: undefined,
      total_pl: undefined,
      _treeKind: 'instrument-group',
      _treeDepth: depth + 1,
      _treeCanExpand: false,
      _treeParent: investment,
      _treeActions: '',
    });

    const instruments = this.getInstruments(id);
    if (instruments.length === 0) {
      rows.push({
        ...investment,
        description: '',
        current_value: undefined,
        net_contributed: undefined,
        total_pl: undefined,
        _treeKind: 'empty',
        _treeDepth: depth + 2,
        _treeCanExpand: false,
        _treeParent: investment,
        _treeEmptyMessage: this.availableInstrumentOptions(id).length === 0
          ? 'investments_instrument.no_available_instruments'
          : 'investments_instrument.none',
        _treeActions: '',
      });
      return;
    }

    for (const instrument of instruments) {
      rows.push({
        ...investment,
        description: this.getInstrumentName(instrument),
        current_value: instrument.market_total ?? instrument.total ?? null,
        net_contributed: undefined,
        total_pl: undefined,
        isin: instrument.isin ?? investment.isin,
        _treeKind: 'instrument',
        _treeDepth: depth + 2,
        _treeCanExpand: false,
        _treeParent: investment,
        _treeInstrument: instrument,
        _treeActions: '',
      });
    }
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
    const id = investment.id;
    if (id == null) {
      return;
    }
    const expanded = new Set(this.expandedInvestments());
    if (expanded.has(id)) {
      expanded.delete(id);
    } else {
      expanded.add(id);
    }
    this.expandedInvestments.set(expanded);
  }

  isExpanded(row: InvestmentTreeRow): boolean {
    const id = row._treeParent.id;
    return id != null && this.expandedInvestments().has(id);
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
    const identifiers = [
      catalog?.isin ?? (legacy ? investmentInstrument.isin : null),
      catalog?.ticker ?? (legacy ? investmentInstrument.ticker : null),
      catalog?.exchange ?? (legacy ? investmentInstrument.market : null),
    ].filter((part): part is string => !!part);
    return [...new Set(identifiers)].join(' · ');
  }

  getInstrumentDetails(investmentInstrument: InvestmentInstrument): string {
    const price = investmentInstrument.market_price ?? investmentInstrument.price_per_unit;
    const percentage = investmentInstrument.market_percentage ?? investmentInstrument.percentage;
    const details = [
      this.getInstrumentIdentifiers(investmentInstrument),
      `${this.formatNumber(investmentInstrument.units, 2, 6)} ${this.translate.instant('investments_instrument.units')}`,
      price == null
        ? null
        : `${this.formatNumber(price, 2, 4)} ${this.translate.instant('investments_instrument.price')}`,
      percentage == null ? null : `${this.formatNumber(percentage, 2, 2)}%`,
    ];
    return details.filter((part): part is string => part !== null && part !== '').join(' · ');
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

  private formatNumber(
    value: unknown,
    minimumFractionDigits: number,
    maximumFractionDigits: number,
  ): string {
    if (value == null || value === '') {
      return '';
    }
    return new Intl.NumberFormat(this.translate.currentLang === 'es' ? 'es-ES' : 'en-US', {
      minimumFractionDigits,
      maximumFractionDigits,
    }).format(Number(value));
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