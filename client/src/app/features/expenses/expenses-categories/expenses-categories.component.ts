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
import { ExpenseCategoryBase as ExpenseCategory } from '@expenses_models/ExpenseCategoryBase';
import { ExpenseCategoryService } from '@expenses_services/expense-category.service';
import { CommonModule } from '@angular/common';
import { ConfirmDialogComponent, ConfirmDialogData } from '@shared/confirm-dialog/confirm-dialog.component';

@Component({
  selector: 'app-expenses-categories',
  standalone: true,
  imports: [DataTableComponent, CommonModule],
  templateUrl: './expenses-categories.component.html',
  styleUrl: './expenses-categories.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ExpensesCategoriesComponent implements OnInit {
  readonly expensesCategories = signal<ExpenseCategory[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  readonly columns = signal<DataTableColumn<any>[]>([]);
  isFormValid = false;
  expensesCategoriesMap: Record<number, string> = {};

  ngOnInit(): void {
    this.metaService.getMeta('expense-category').subscribe(meta => {
      this.formFields = meta.fields;
      this.columns.set([
        { field: 'id', header: 'labels.id', type: 'text', sortable: true },
        ...this.buildColumns(meta.fields)
      ]);
      this.loadExpensesCategories();
    });
  }

  constructor(
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
    private expenseCategoryService: ExpenseCategoryService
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

  loadExpensesCategories() {
    this.isLoading.set(true);
        this.expenseCategoryService.getAll().subscribe({
          next: (data: ApiResponse<ExpenseCategory[]>) => {
            this.expensesCategories.set(data.response);
            this.isLoading.set(false);
          },
          error: (err: any) => {
            this.errorMessage.set('crud.load_accounts');
            this.isLoading.set(false);
          },
        });
  }

    edit(expensecategory: ExpenseCategory): void {
      this.openDialog(expensecategory);
    }

    add(): void {
      this.openDialog();
    }

    openDialog(data?: ExpenseCategory): void {
      const dialogRef = this.dialog.open(GenericDialogComponent, {
        data: {
          title: data ? 'dialogs.edit_expense_category' : 'dialogs.new_expense_category',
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

    delete(expenseCategory: ExpenseCategory): void {
      const options = this.expensesCategories()
        .filter(category => category.id !== expenseCategory.id)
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
          this.expenseCategoryService.deleteAndReassign(expenseCategory.id!, reassignToId).subscribe({
            next: (response) => {
              this.expensesCategories.update(rows => rows.filter(row => row.id !== expenseCategory.id));
              this.toastService.showToast(response, environment.toastType.Success, {});
            },
            error: (error) => this.toastService.showError(error),
          });
        }
      });
    }

    update(expensecategory: ExpenseCategory): void {
          this.expenseCategoryService.update(expensecategory.id!, expensecategory).subscribe({
            next: (response: ApiResponse<ExpenseCategory>) => {
              this.isLoading.set(false);
              this.toastService.showToast(
                response,
                environment.toastType.Success,
                {}
              );
              const updateIExpenseCategory = response.response;
              this.expensesCategories.update(rows => {
                const index = rows.findIndex((r) => r.id === updateIExpenseCategory.id);
                if (index !== -1) {
                  const next = [...rows];
                  next[index] = updateIExpenseCategory;
                  return next;
                }
                return rows;
              });
            },
            error: (error: any) => {
              console.error('Error updating expense categories:', error.error);
              this.isLoading.set(false);
              this.toastService.showError(error);
            },
          });
        }
    create(expensecategory: ExpenseCategory): void {
      this.expenseCategoryService.create(expensecategory).subscribe({
        next: (response: ApiResponse<ExpenseCategory>) => {
          this.isLoading.set(false);
          this.toastService.showToast(
            response,
            environment.toastType.Success,
            {}
          );
          const newExpenseCategory = response.response;
          this.expensesCategories.update(rows => [...rows, newExpenseCategory]);
        },
        error: (error: any) => {
          console.error('Error creating expense category:', error.error);
          this.isLoading.set(false);
          this.errorMessage.set('crud.create_expense_category');
          this.toastService.showError(error);
        },
      });
    }
}