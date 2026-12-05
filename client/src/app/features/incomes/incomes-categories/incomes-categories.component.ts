import { ChangeDetectionStrategy, Component, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { MetaService } from '@core_services/meta.service';
import { IncomeCategoryBase as IncomeCategory } from '@incomes_models/IncomeCategoryBase';
import { IncomeCategoryService } from '@incomes_services/income-category.service';
import { ConfirmDialogComponent, ConfirmDialogData } from '@shared/confirm-dialog/confirm-dialog.component';
@Component({
  selector: 'app-incomes-categories',
  imports: [DataTableComponent],
  templateUrl: './incomes-categories.component.html',
  styleUrl: './incomes-categories.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class IncomesCategoriesComponent implements OnInit {
  readonly incomesCategories = signal<IncomeCategory[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  readonly columns = signal<DataTableColumn<any>[]>([]);
  isFormValid = false;
  incomesCategoriesMap: Record<number, string> = [];
  ngOnInit(): void {
    this.metaService.getMeta('income-category').subscribe(meta => {
      this.formFields = meta.fields;
      this.columns.set([
        { field: 'id', header: 'labels.id', type: 'text', sortable: true },
        ...this.buildColumns(meta.fields)
      ]);
      this.loadIncomesCategories();
    });
  }
  constructor(
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
    private incomeCategoryService: IncomeCategoryService
  ) {}

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<any>[] {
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

  loadIncomesCategories() {
    this.isLoading.set(true);
    this.incomeCategoryService.getAll().subscribe({
      next: (data: ApiResponse<IncomeCategory[]>) => {
        this.incomesCategories.set(data.response);
        this.isLoading.set(false);
      },
      error: (err) => {
        this.errorMessage.set('crud.load_accounts');
        this.isLoading.set(false);
      },
    });
  }
    edit(incomecategory: IncomeCategory): void {
      this.openDialog(incomecategory);
    }

    add(): void {
      this.openDialog();
    }
  openDialog(data?: IncomeCategory): void {
      const dialogRef = this.dialog.open(GenericDialogComponent, {
        data: {
          title: data ? 'dialogs.edit_income_category' : 'dialogs.new_income_category',
          fields: this.formFields,
          initialData: data || {},
        },
      });

      dialogRef.afterClosed().subscribe((result) => {
        if (result) {
          result.id ? this.update(result) : this.create(result);
        }
      });
    }

    delete(incomeCategory: IncomeCategory): void {
      const options = this.incomesCategories()
        .filter(category => category.id !== incomeCategory.id)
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
          this.incomeCategoryService.deleteAndReassign(incomeCategory.id!, reassignToId).subscribe({
            next: (response) => {
              this.incomesCategories.update(rows => rows.filter(row => row.id !== incomeCategory.id));
              this.toastService.showToast(response, environment.toastType.Success, {});
            },
            error: (error) => this.toastService.showError(error),
          });
        }
      });
    }

    update(incomecategory: IncomeCategory): void {
      this.incomeCategoryService.update(incomecategory.id!, incomecategory).subscribe({
        next: (response: ApiResponse<IncomeCategory>) => {
          this.isLoading.set(false);
          this.toastService.showToast(
            response,
            environment.toastType.Success,
            {}
          );
          const updateIncomeCategory = response.response;
          this.incomesCategories.update(rows => {
            const index = rows.findIndex((r) => r.id === updateIncomeCategory.id);
            if (index !== -1) {
              const next = [...rows];
              next[index] = updateIncomeCategory;
              return next;
            }
            return rows;
          });
        },
        error: (error) => {
          console.error('Error updating income categories:', error.error);
          this.isLoading.set(false);
          this.toastService.showError(error);
        },
      });
    }

    create(incomecategory: IncomeCategory): void {
      this.incomeCategoryService.create(incomecategory).subscribe({
        next: (response: ApiResponse<IncomeCategory>) => {
          this.isLoading.set(false);
          this.toastService.showToast(
            response,
            environment.toastType.Success,
            {}
          );
          const newIncomeCategory = response.response;
          this.incomesCategories.update(rows => [...rows, newIncomeCategory]);
        },
        error: (error) => {
          console.error('Error creating income category:', error.error);
          this.isLoading.set(false);
          this.errorMessage.set('crud.create_income_category');
          this.toastService.showError(error);
        },
      });
    }
}