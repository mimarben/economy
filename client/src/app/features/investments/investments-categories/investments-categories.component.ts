import { ChangeDetectionStrategy, Component, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { forkJoin } from 'rxjs';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { DataTableCellDirective } from '@shared/data-table/data-table-cell.directive';
import { TranslateModule } from '@ngx-translate/core';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { MetaService } from '@core_services/meta.service';
import { environment } from '@env/environment';
import { InvestmentCategoryBase as InvestmentCategory } from '@investments_models/InvestmentCategoryBase';
import { InvestmentCategoryService } from '@investments_services/investment-category.service';
import { ConfirmDialogComponent, ConfirmDialogData } from '@shared/confirm-dialog/confirm-dialog.component';

@Component({
  selector: 'app-investmentsCategories-categories',
  standalone: true,
  imports: [DataTableComponent, DataTableCellDirective, TranslateModule],
  templateUrl: './investments-categories.component.html',
  styleUrl: './investments-categories.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class InvestmentsCategoriesComponent implements OnInit {
  readonly investmentsCategories = signal<InvestmentCategory[]>([]);
  readonly errorMessage = signal('');
  readonly isLoading = signal(false);
  formFields: FormFieldConfig[] = [];
  readonly columns = signal<DataTableColumn<InvestmentCategory>[]>([]);

  constructor(
    private investmentCategoryService: InvestmentCategoryService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
  ) {}

  ngOnInit(): void {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      categories: this.investmentCategoryService.getAll(),
      meta: this.metaService.getMeta('investment-category'),
    }).subscribe({
      next: ({ categories, meta }) => {
        this.investmentsCategories.set(categories.response);
        this.formFields = this.formFactory.enrichMetadataFields(meta.fields);
        this.columns.set(this.buildColumns(this.formFields));
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_investment_categories');
        this.isLoading.set(false);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<InvestmentCategory>[] {
    return fields.map(field => this.mapToDataTableColumn(field));
  }

  private mapToDataTableColumn(field: FormFieldConfig): DataTableColumn<any> {
    let type: DataTableColumn<any>['type'] = 'text';
    if (field.type === 'date') type = 'date';
    else if (field.type === 'checkbox') type = 'category';
    else if (field.type === 'number') type = 'text';
    else if (field.type === 'select') type = 'category';

    return {
      field: field.key,
      header: field.label,
      type,
      sortable: true,
    };
  }

  editInvestmentCategory(investmentCategory: InvestmentCategory): void {
    this.openDialog(investmentCategory);
  }

  addInvestmentInvestmentCategory(): void {
    this.openDialog();
  }

  openDialog(data?: InvestmentCategory): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_investment_category' : 'dialogs.new_investment_category',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateInvestmentCategory(result) : this.createInvestmentCategory(result);
      }
    });
  }

  deleteInvestmentCategory(investmentCategory: InvestmentCategory): void {
    const options = this.investmentsCategories()
      .filter(category => category.id !== investmentCategory.id)
      .map(category => ({ id: category.id!, name: category.name || '' }));

    const dialogRef = this.dialog.open(ConfirmDialogComponent, {
      data: {
        title: 'category_delete.title',
        message: 'category_delete.message',
        confirmLabel: 'category_delete.confirm',
        cancelLabel: 'common.cancel',
        destructive: true,
        replacementRequired: true,
        replacementOptions: options,
      } satisfies ConfirmDialogData,
    });

    dialogRef.afterClosed().subscribe((reassignToId: number | null) => {
      if (typeof reassignToId === 'number') {
        this.investmentCategoryService.deleteAndReassign(investmentCategory.id!, reassignToId).subscribe({
          next: (response) => {
            this.investmentsCategories.update(rows => rows.filter(row => row.id !== investmentCategory.id));
            this.toastService.showToast(response, environment.toastType.Success, {});
          },
          error: (error) => this.toastService.showError(error),
        });
      }
    });
  }

  updateInvestmentCategory(investmentCategory: InvestmentCategory): void {
    this.investmentCategoryService.update(investmentCategory.id!, investmentCategory).subscribe({
      next: (response: ApiResponse<InvestmentCategory>) => {
        const updated = response.response;
        this.investmentsCategories.update(rows => {
          const index = rows.findIndex((h) => h.id === updated.id);
          if (index !== -1) {
            const next = [...rows];
            next[index] = updated;
            return next;
          }
          return rows;
        });
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }

  createInvestmentCategory(investmentCategory: InvestmentCategory): void {
    this.investmentCategoryService.create(investmentCategory).subscribe({
      next: (response: ApiResponse<InvestmentCategory>) => {
        this.investmentsCategories.update(rows => [...rows, response.response]);
        this.toastService.showToast(response, environment.toastType.Success, {});
      },
      error: (err) => {
        this.toastService.showError(err);
      },
    });
  }
}