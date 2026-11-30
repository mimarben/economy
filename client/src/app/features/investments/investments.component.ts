import { TranslateService } from '@ngx-translate/core';
import { inject, Component, ChangeDetectorRef, OnInit } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { GenericTableComponent, TableColumn } from '@shared/generic-table/generic-table.component';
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
import {
  COMPOSITION_EDITOR_DIALOG_CONFIG,
  InvestmentCompositionEditorComponent,
  InvestmentCompositionEditorData,
} from './investment-composition-editor/investment-composition-editor.component';
import { InstrumentService } from '@investments_services/instrument.service';
import { Instrument } from '@investments_models/Instrument';

@Component({
  selector: 'app-investments',
  imports: [GenericTableComponent],
  templateUrl: './investments.component.html',
  styleUrl: './investments.component.css'
})
export class InvestmentsComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  investments: Investment[] = [];
  filterValue = '';
  errorMessage = '';
  isLoading = false;
  formFields: FormFieldConfig[] = [];
  columns: TableColumn<Investment>[] = [];
  accountMap: Record<number, string> = {};
  categoryMap: Record<number, string> = {};

  constructor(
    private investmentService: InvestmentService,
    private accountService: AccountService,
    private investmentCategoryService: InvestmentCategoryService,
    private metaService: MetaService,
    private utilsService: UtilsService,
    private cdr: ChangeDetectorRef,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private instrumentService: InstrumentService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading = true;
    forkJoin({
      investments: this.investmentService.getAll(),
      meta: this.metaService.getMeta('investment'),
      accounts: this.accountService.getAll(),
      categories: this.investmentCategoryService.getAll(),
      instruments: this.instrumentService.getAll(),
    }).subscribe({
      next: ({ investments, meta, accounts, categories, instruments }) => {
        this.investments = (investments.response as Investment[]).sort(
          (a, b) => new Date(b.date ?? '').getTime() - new Date(a.date ?? '').getTime()
        );

        this.accountMap = Object.fromEntries(
          accounts.response.map((a: Account) => [a.id as number, a.name])
        );
        this.categoryMap = Object.fromEntries(
          categories.response.map((c: InvestmentCategory) => [c.id as number, c.name])
        );

        const relationOptions = {
          account: accounts.response.map((a: Account) => ({ value: a.id as number, label: a.name })),
          'investment-category': categories.response.map((c: InvestmentCategory) => ({ value: c.id as number, label: c.name })),
          instrument: instruments.response.map((instrument: Instrument) => ({
            value: instrument.id as number,
            label: instrument.name,
          })),
        };

        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, relationOptions);
        const baseCols = this.formFactory.getTableColumnsFromMetadata<Investment>(this.formFields);
        this.columns = baseCols.map((col) => {
          if (col.key === 'account_id') return { ...col, formatter: (v: number) => this.accountMap[v] ?? String(v) };
          if (col.key === 'category_id') return { ...col, formatter: (v: number) => this.categoryMap[v] ?? String(v) };
          if (col.key === 'date') return { ...col, formatter: (v: string) => this.utilsService.formatDateLong(v) };
          if (col.key === 'amount') return {
            ...col,
            formatter: (v: number, row: any) => {
              if (v == null) return '—';
              const cur = row?.currency || 'EUR';
              if (['BTC', 'ETH', 'USDC', 'DOGE', 'LTC', 'XRP', 'XLM', 'ADA', 'DOT', 'SOL', 'SHIB', 'TRX'].includes(cur)) {
                return `${v.toFixed(8).replace(/0+$/, '').replace(/\.$/, '')} ${cur}`;
              }
              return `${v.toFixed(2)} €`;
            },
          };
          return col;
        });

        this.isLoading = false;
        this.cdr.detectChanges();
      },
      error: () => {
        this.errorMessage = 'crud.load_investments';
        this.isLoading = false;
      },
    });
  }

  editInvestment(investment: Investment): void {
    this.openDialog(investment);
  }

  addInvestment(): void {
    this.openDialog();
  }

  manageComposition(investment: Investment): void {
    this.dialog.open<InvestmentCompositionEditorComponent, InvestmentCompositionEditorData>(
      InvestmentCompositionEditorComponent, {
        data: {
          instrumentId: investment.instrument_id ?? null,
          investmentName: investment.description,
        },
        ...COMPOSITION_EDITOR_DIALOG_CONFIG,
      },
    );
  }

  duplicateInvestment(investment: Investment): void {
    const { id: _id, ...copy } = investment as any;
    this.openDialog(copy);
  }

  deleteInvestment(investment: Investment): void {
    if (!confirm(this.translate.instant('confirm.delete_investment', { name: investment.description }))) return;
    this.investmentService.delete(investment.id!).subscribe({
      next: () => {
        this.investments = this.investments.filter(i => i.id !== investment.id);
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showError(err);
      },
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
        const index = this.investments.findIndex((h) => h.id === updated.id);
        if (index !== -1) {
          this.investments[index] = updated;
          this.investments = [...this.investments];
        }
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  createInvestment(investment: Investment): void {
    this.investmentService.create(investment).subscribe({
      next: (response: ApiResponse<Investment>) => {
        this.investments.push(response.response);
        this.investments = [...this.investments];
        this.toastService.showToast(response, environment.toastType.Success, {});
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  applyFilter(event: Event) {
    this.filterValue = (event.target as HTMLInputElement).value.trim().toLowerCase();
  }
}
