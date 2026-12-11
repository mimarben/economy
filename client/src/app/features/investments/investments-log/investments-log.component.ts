import { TranslateService } from '@ngx-translate/core';
import { inject, Component, OnInit, ChangeDetectionStrategy, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { TranslateModule } from '@ngx-translate/core';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableCellDirective } from '@shared/data-table/data-table-cell.directive';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';
import { InvestmentLogBase as InvestmentLog } from '@investments_models/InvestmentLogBase';
import { InvestmentBase as Investment } from '@investments_models/InvestmentBase';
import { Instrument } from '@investments_models/Instrument';
import { InvestmentInstrument } from '@investments_models/InvestmentInstrument';
import { AccountBase as Account } from '@finance_models/AccountBase';
import { AccountService } from '@finance_services/account.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { InvestmentLogService, InvestmentTransfer } from '@investments_services/investment-log.service';
import { InvestmentService } from '@investments_services/investment.service';
import { InstrumentService } from '@investments_services/instrument.service';
import { InvestmentInstrumentService } from '@investments_services/investment-instrument.service';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { MetaService } from '@core_services/meta.service';
import { UtilsService } from '@app/utils/utils.service';
import { calculateTradeTotal, withTradeCalculation, withValuationCalculation } from './trade-calculation';

@Component({
  selector: 'app-investments-log',
  imports: [DataTableComponent, DataTableCellDirective, MatButtonModule, TranslateModule],
  templateUrl: './investments-log.component.html',
  styleUrl: './investments-log.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class InvestmentsLogComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  readonly investmentlogs = signal<InvestmentLog[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  readonly columns = signal<DataTableColumn<InvestmentLog>[]>([]);
  investmentMap: Record<number, string> = {};
  instrumentLegMap: Record<number, string> = {};
  /** ISIN (o ticker) de cada pierna; vacío cuando el instrumento no lo tiene. */
  instrumentCodeMap: Record<number, string> = {};
  private investmentById: Record<number, Investment> = {};
  private accounts: Account[] = [];
  private instrumentsByInvestment: Record<number, InvestmentInstrument[]> = {};
  private instrumentLegById: Record<number, InvestmentInstrument> = {};
  private instrumentMap: Record<number, Instrument> = {};
  transferOptions: { value: number; label: string }[] = [];

  constructor(
    private investmentlogService: InvestmentLogService,
    private investmentService: InvestmentService,
    private accountService: AccountService,
    private instrumentService: InstrumentService,
    private instrumentLegService: InvestmentInstrumentService,
    private metaService: MetaService,
    private utilsService: UtilsService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      logs: this.investmentlogService.getAll(),
      meta: this.metaService.getMeta('investment-log'),
      investments: this.investmentService.getAll(),
      instruments: this.instrumentService.getAll(),
      accounts: this.accountService.getAll(),
    }).subscribe({
      next: ({ logs, meta, investments, instruments, accounts }) => {
        this.investmentlogs.set((logs.response as InvestmentLog[])
          .map(log => this.withCalculatedTotal(log))
          .sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime())
        );

        this.instrumentMap = Object.fromEntries(
          instruments.response
            .filter((instrument: Instrument) => instrument.id != null)
            .map((instrument: Instrument) => [instrument.id as number, instrument]),
        );
        this.accounts = accounts.response as Account[];
        const names = new Map(investments.response.map(i => [i.id, i.description]));
        this.investmentById = Object.fromEntries(
          investments.response.map((investment: Investment) => [
            investment.id as number,
            investment,
          ]),
        );
        this.investmentMap = Object.fromEntries(investments.response.map((i: Investment) => [
          i.id, [
            i.parent_investment_id ? names.get(i.parent_investment_id) : null,
            i.description,
            i.isin,
          ].filter(Boolean).join(' · '),
        ]));

        const investmentIds = investments.response.map(
          (investment: Investment) => investment.id as number,
        );
        if (!investmentIds.length) {
          this.finishLoading(meta.fields, investments.response, {}, this.accounts);
          return;
        }
        this.instrumentLegService.getByInvestments(investmentIds).subscribe({
          next: legs => this.finishLoading(
            meta.fields,
            investments.response,
            legs.response,
            this.accounts,
          ),
          error: () => {
            this.errorMessage.set('crud.load_investment_log');
            this.isLoading.set(false);
          },
        });
      },
      error: () => {
        this.errorMessage.set('crud.load_investment_log');
        this.isLoading.set(false);
      },
    });
  }

  private finishLoading(
    metadataFields: FormFieldConfig[],
    investments: Investment[],
    legsByInvestment: Record<string, InvestmentInstrument[]>,
    accounts: Account[],
  ): void {
    this.instrumentsByInvestment = {};
    this.instrumentLegById = {};
    this.instrumentLegMap = {};
    this.instrumentCodeMap = {};
    investments.forEach(investment => {
      const investmentId = investment.id as number;
      const legs = legsByInvestment[String(investmentId)] ?? [];
      this.instrumentsByInvestment[investmentId] = legs;
      legs.forEach(leg => {
        if (leg.id == null) return;
        this.instrumentLegById[leg.id] = leg;
        const catalogInstrument = leg.instrument_id == null
          ? undefined
          : this.instrumentMap[leg.instrument_id];
        const code = this.legCode(leg);
        this.instrumentCodeMap[leg.id] = code;
        const name = catalogInstrument?.name
          ?? catalogInstrument?.ticker
          ?? leg.ticker
          ?? catalogInstrument?.isin
          ?? leg.isin
          ?? String(leg.id);
        this.instrumentLegMap[leg.id] = this.joinParts(this.investmentMap[investmentId], name);
      });
    });
    this.transferOptions = investments.flatMap(investment => {
      const investmentId = investment.id as number;
      const childIds = investments
        .filter(child => child.parent_investment_id === investmentId)
        .map(child => child.id as number);
      return (this.instrumentsByInvestment[investmentId] ?? [])
        .filter(leg => leg.id != null && !childIds.some(childId =>
          (this.instrumentsByInvestment[childId] ?? []).some(childLeg =>
            leg.instrument_id != null && childLeg.instrument_id === leg.instrument_id,
          ),
        ))
        .map(leg => ({
          value: leg.id as number,
          label: this.legLabel(leg.id),
        }));
    });

    const relationOptions = {
      investment: investments.filter(investment => investment.parent_investment_id == null).map(investment => ({
        value: investment.id as number,
        label: investment.description,
      })),
      account: accounts.map(account => ({
        value: account.id as number,
        label: this.accountLabel(account),
      })),
      'investment-instrument': Object.keys(this.instrumentLegMap).map(id => ({
        value: Number(id),
        label: this.legLabel(Number(id)),
      })),
    };

    this.formFields = this.formFactory
      .enrichMetadataFields(metadataFields, relationOptions)
      // El origen (manual/proveedor) lo decide el backend; no es un dato útil aquí.
      .filter(field => field.key !== 'origin')
      .map(field => field.key === 'action' ? {
        ...field,
        options: field.options?.map(option => option.value === 'deposit'
          ? { ...option, label: 'investments_log.contribution' }
          : option),
      } : field.key === 'source_account_id' ? {
        ...field,
        required: true,
      } : field);

    const instrumentField = this.formFields.find(field => field.key === 'investment_instrument_id');
    if (instrumentField) {
      instrumentField.requiredWhen = form => {
        const investmentId = Number(form.get('investment_id')?.value);
        const action = form.get('action')?.value;
        return ['buy', 'sell', 'transfer'].includes(action)
          && this.instrumentLegsFor(investmentId).length > 0;
      };
    }

    const baseCols = this.buildColumns(this.formFields);
    this.columns.set(baseCols.map((col) => {
      if (col.field === 'investment_id') return { ...col, formatter: (value: unknown) => this.investmentMap[value as number] ?? String(value) };
      if (col.field === 'investment_instrument_id') {
        return { ...col, formatter: (value: unknown) => this.instrumentCellText(value) };
      }
      if (col.field === 'source_account_id') {
        return {
          ...col,
          formatter: (value: unknown) => {
            const account = this.accounts.find(item => item.id === Number(value));
            return account ? this.accountLabel(account) : String(value ?? '—');
          },
        };
      }
      if (col.field === 'date') return { ...col, formatter: (value: unknown) => this.utilsService.formatDateShortStr(value as string) };
      if (col.field === 'invested_amount') {
        return {
          ...col,
          header: 'investments_log.trade_total',
          type: 'amount' as const,
          currencyField: 'currency' as const,
          footer: 'sum' as const,
          // El total de un fondo (unidades × valor liquidativo) tiene 3 decimales.
          decimals: 3,
        };
      }
      if (col.field === 'quantity' || col.field === 'price_per_unit') {
        return {
          ...col,
          formatter: (value: unknown, _row: InvestmentLog) => value == null ? '—' : new Intl.NumberFormat(
            this.translate.getCurrentLang() === 'es' ? 'es-ES' : 'en',
            { minimumFractionDigits: col.field === 'quantity' ? 0 : 2, maximumFractionDigits: 8 },
          ).format(value as number),
        };
      }
      return col;
    }));

    this.isLoading.set(false);
  }

  openDialog(data?: Partial<InvestmentLog>): void {
    const fields = this.formFields.map(field => ({
      ...field,
      options: field.options?.filter(option =>
        field.key !== 'action'
        || ['buy', 'sell', 'deposit', 'withdraw', 'hold'].includes(option.value)
        || option.value === data?.action,
      ),
    }));
    const investmentField = fields.find(field => field.key === 'investment_id');
    const sourceAccountField = fields.find(field => field.key === 'source_account_id');
    const instrumentField = fields.find(field => field.key === 'investment_instrument_id');
    const actionField = fields.find(field => field.key === 'action');
    const currentValueField = fields.find(field => field.key === 'current_value');
    const feesField = fields.find(field => field.key === 'fees');
    const amountField = fields.find(field => field.key === 'invested_amount');
    if (instrumentField) {
      instrumentField.fullWidth = true;
    }
    if (currentValueField) {
      currentValueField.visibleWhen = form => form.get('action')?.value === 'hold';
      currentValueField.requiredWhen = form => form.get('action')?.value === 'hold'
        && !(form.get('quantity')?.value && form.get('price_per_unit')?.value);
    }
    if (feesField) {
      feesField.visibleWhen = form => form.get('action')?.value !== 'hold';
    }
    if (amountField) {
      amountField.visibleWhen = form => form.get('action')?.value !== 'hold';
    }
    if (actionField) {
      const onActionChange = actionField.onChange;
      actionField.onChange = (value, form) => {
        onActionChange?.(value, form);
        if (value !== 'hold') {
          form?.get('current_value')?.setValue(null, { emitEvent: false });
          return;
        }
        if (form) {
          const investmentId = Number(form.get('investment_id')?.value);
          const legs = this.instrumentLegsFor(investmentId);
          let selectedLeg = Number(form.get('investment_instrument_id')?.value);
          if (!selectedLeg && legs.length === 1 && legs[0].id != null) {
            selectedLeg = legs[0].id;
            form.get('investment_instrument_id')?.setValue(selectedLeg, { emitEvent: false });
          }
          const units = this.instrumentLegById[selectedLeg]?.units;
          if (units != null && !form.get('quantity')?.value) {
            form.get('quantity')?.setValue(units, { emitEvent: false });
          }
        }
      };
    }
    const selectedInvestmentId = data?.investment_id == null
      ? null
      : this.rootInvestmentId(Number(data.investment_id));
    const setSourceAccountOptions = (
      investmentId: number | null,
      form?: { get: (name: string) => { value: unknown; setValue: (value: unknown) => void } | null },
    ) => {
      if (!sourceAccountField) return;
      const investment = investmentId == null ? null : this.investmentById[investmentId];
      const investmentAccount = investment == null
        ? null
        : this.accounts.find(account => account.id === investment.account_id);
      const options = investment == null || investmentAccount == null
        ? []
        : this.accounts
          .filter(account =>
            account.bank_id === investmentAccount.bank_id
            && account.currency === investment.currency,
          )
          .map(account => ({
            value: account.id as number,
            label: this.accountLabel(account),
          }));
      const existingSource = data?.source_account_id == null
        ? null
        : this.accounts.find(account => account.id === data.source_account_id);
      if (
        existingSource
        && !options.some(option => option.value === existingSource.id)
      ) {
        options.push({
          value: existingSource.id as number,
          label: this.accountLabel(existingSource),
        });
      }
      sourceAccountField.options = options;

      const control = form?.get('source_account_id');
      if (
        control
        && !options.some(option => option.value === Number(control.value))
      ) {
        control.setValue(investmentAccount?.id ?? null);
      }
    };
    setSourceAccountOptions(selectedInvestmentId);
    const setInstrumentOptions = (investmentId: number | null) => {
      const legs = investmentId == null ? [] : this.instrumentLegsFor(investmentId);
      if (instrumentField) {
        instrumentField.options = legs
          .filter(leg => leg.id != null)
          .map(leg => ({
            value: leg.id as number,
            label: this.instrumentLegOptionLabel(leg),
          }));
      }
    };
    setInstrumentOptions(selectedInvestmentId);
    if (investmentField) {
      investmentField.onChange = (value, form) => {
        const selectedId = value == null || value === '' ? null : Number(value);
        setInstrumentOptions(selectedId);
        setSourceAccountOptions(selectedId, form);
        const selectedLegId = form?.get('investment_instrument_id')?.value;
        if (selectedLegId != null && !instrumentField?.options?.some(option => option.value === selectedLegId)) {
          form?.get('investment_instrument_id')?.setValue(null);
        }
      };
    }
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      width: 'min(960px, calc(100vw - 32px))',
      maxWidth: '960px',
      data: {
        title: data?.id ? 'dialogs.edit_investment_log' : 'dialogs.new_investment_log',
        description: 'investments_log.trade_calculation_hint',
        fields: withValuationCalculation(withTradeCalculation(fields, data)),
        initialData: data
          ? { ...data, investment_id: selectedInvestmentId ?? data.investment_id }
          : { date: new Date(), action: 'buy', fees: 0 },
        wide: true,
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        const resolved = this.resolveLogInvestment(result);
        resolved.id ? this.update(resolved) : this.create(resolved);
      }
    });
  }

  private rootInvestmentId(investmentId: number): number {
    return this.investmentById[investmentId]?.parent_investment_id ?? investmentId;
  }

  private accountLabel(account: Account): string {
    return account.iban
      ? `${account.name} · ${account.iban}`
      : account.name;
  }

  private instrumentLegsFor(investmentId: number): InvestmentInstrument[] {
    const rootId = this.rootInvestmentId(investmentId);
    const memberIds = Object.values(this.investmentById)
      .filter(investment => investment.parent_investment_id === rootId)
      .map(investment => investment.id as number);
    const investmentIds = memberIds.length ? memberIds : [rootId];
    return investmentIds.flatMap(id => this.instrumentsByInvestment[id] ?? []);
  }

  /** ISIN del instrumento de una pierna; si no tiene, su ticker o símbolo. */
  private legCode(leg: InvestmentInstrument): string {
    const catalogInstrument = leg.instrument_id == null
      ? undefined
      : this.instrumentMap[leg.instrument_id];
    return catalogInstrument?.isin
      ?? leg.isin
      ?? catalogInstrument?.ticker
      ?? leg.ticker
      ?? '';
  }

  /**
   * Une partes con ' · ': descarta las vacías, las repetidas y las que ya
   * contiene otra parte más larga (el fondo se nombra igual que el instrumento).
   */
  private joinParts(...parts: (string | null | undefined)[]): string {
    const values = parts.filter((part): part is string => !!part);
    return values
      .filter((part, index) => !values.some(
        (other, otherIndex) => otherIndex !== index && other.length > part.length && other.includes(part),
      ))
      .filter((part, index, all) => all.indexOf(part) === index)
      .join(' · ');
  }

  /** Etiqueta de una pierna: cartera · fondo · instrumento · ISIN. */
  private legLabel(legId: number | null | undefined): string {
    if (legId == null) return '—';
    return this.joinParts(this.instrumentLegMap[legId], this.instrumentCodeMap[legId])
      || String(legId);
  }

  /** Texto de la columna instrumento: buscador, orden y CSV incluyen el ISIN. */
  private instrumentCellText(value: unknown): string {
    if (value == null || value === '') return '—';
    return this.legLabel(Number(value));
  }

  /** Primera línea de la celda: la pierna sin el código. */
  instrumentCellLabel(value: unknown): string {
    if (value == null || value === '') return '—';
    return this.instrumentLegMap[Number(value)] ?? String(value);
  }

  /** Segunda línea de la celda: ISIN (o ticker) del instrumento. */
  instrumentCellCode(value: unknown): string {
    if (value == null || value === '') return '';
    return this.instrumentCodeMap[Number(value)] ?? '';
  }

  private instrumentLegOptionLabel(leg: InvestmentInstrument): string {
    const investment = this.investmentById[leg.investment_id];
    const catalogInstrument = leg.instrument_id == null
      ? undefined
      : this.instrumentMap[leg.instrument_id];
    const code = this.legCode(leg);
    const name = catalogInstrument?.name
      ?? catalogInstrument?.ticker
      ?? leg.ticker
      ?? (code || investment?.description);
    return this.joinParts(name, code);
  }

  private resolveLogInvestment(log: InvestmentLog): InvestmentLog {
    const leg = log.investment_instrument_id == null
      ? undefined
      : this.instrumentLegById[log.investment_instrument_id];
    return leg ? { ...log, investment_id: leg.investment_id } : log;
  }

  private withCalculatedTotal(log: InvestmentLog): InvestmentLog {
    if (log.invested_amount != null || !['buy', 'sell'].includes(log.action)) {
      return log;
    }
    const total = calculateTradeTotal(log.quantity, log.price_per_unit, log.fees ?? 0);
    return total == null ? log : { ...log, invested_amount: total };
  }

  edit(investmentlog: InvestmentLog): void {
    if (investmentlog.external_ref?.startsWith('instrument-transfer:')) {
      this.toastService.error('investments_log.transfer_edit_unsupported');
      return;
    }
    this.openDialog(investmentlog);
  }

  add(): void {
    this.openDialog();
  }

  duplicate(investmentlog: InvestmentLog): void {
    if (investmentlog.external_ref?.startsWith('instrument-transfer:')) {
      this.toastService.error('investments_log.transfer_edit_unsupported');
      return;
    }
    const { id: _id, ...copy } = investmentlog as any;
    this.openDialog(copy);
  }

  deleteLog(investmentlog: InvestmentLog): void {
    if (!confirm(this.translate.instant('confirm.delete_investment_log'))) return;
    this.investmentlogService.delete(investmentlog.id!).subscribe({
      next: () => {
        this.investmentlogs.update(arr => arr.filter(l =>
          l.id !== investmentlog.id && (!investmentlog.external_ref?.startsWith('instrument-transfer:')
            || l.external_ref !== investmentlog.external_ref),
        ));
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  openTransferDialog(): void {
    const fields: FormFieldConfig[] = [
      { key: 'date', label: 'fields.date', type: 'date', required: true },
      { key: 'source_leg_id', label: 'investments_log.transfer_source', type: 'select', required: true, options: this.transferOptions, fullWidth: true },
      { key: 'source_quantity', label: 'investments_log.transfer_source_quantity', type: 'number', required: true, min: 0.00000001 },
      { key: 'target_leg_id', label: 'investments_log.transfer_target', type: 'select', required: true, options: this.transferOptions, fullWidth: true },
      { key: 'target_quantity', label: 'investments_log.transfer_target_quantity', type: 'number', required: true, min: 0.00000001 },
      { key: 'note', label: 'fields.note', type: 'text' },
    ];
    this.dialog.open(GenericDialogComponent, {
      width: 'min(960px, calc(100vw - 32px))',
      maxWidth: '960px',
      data: {
        title: 'investments_log.transfer_title',
        description: 'investments_log.transfer_hint',
        fields,
        initialData: { date: new Date() },
        wide: true,
      },
    }).afterClosed().subscribe((result: InvestmentTransfer | undefined) => {
      if (!result) return;
      this.investmentlogService.transfer(result).subscribe({
        next: response => {
          this.investmentlogs.update(logs => [...response.response, ...logs]);
          this.toastService.showToast(response, environment.toastType.Success, {});
        },
        error: error => this.toastService.showError(error),
      });
    });
  }

  update(investmentlog: InvestmentLog): void {
    this.investmentlogService.update(investmentlog.id!, investmentlog).subscribe({
      next: (response: ApiResponse<InvestmentLog>) => {
        const updated = this.withCalculatedTotal(response.response);
        this.investmentlogs.update(arr => {
          const index = arr.findIndex((h) => h.id === updated.id);
          if (index !== -1) {
            const newArr = [...arr];
            newArr[index] = updated;
            return newArr;
          }
          return arr;
        });
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  create(investmentlog: InvestmentLog): void {
    this.investmentlogService.create(investmentlog).subscribe({
      next: (response: ApiResponse<InvestmentLog>) => {
        this.investmentlogs.update(arr => [...arr, this.withCalculatedTotal(response.response)]);
        this.toastService.showToast(response, environment.toastType.Success, {});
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
      log.investment_instrument_id?.toString(),
      this.instrumentLegMap[log.investment_instrument_id!],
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

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<InvestmentLog>[] {
    return fields.map(field => ({
      field: field.key,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
    })) as DataTableColumn<InvestmentLog>[];
  }

  private columnType(field: FormFieldConfig): DataTableColumn<InvestmentLog>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}