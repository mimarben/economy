import { ChangeDetectionStrategy, Component, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { BankBase as Bank } from '@finance_models/BankBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { BankService } from '@finance_services/bank.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { MetaService } from '@core_services/meta.service';
import { forkJoin } from 'rxjs';


@Component({
  selector: 'app-accounts',
  imports: [DataTableComponent],
  templateUrl: './banks.component.html',
  styleUrls: ['./banks.component.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class BanksComponent implements OnInit {
  readonly banks = signal<Bank[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  isFormValid = false;

  readonly columns = signal<DataTableColumn<Bank>[]>([]);


  constructor(
    private bankService: BankService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
  ) {}

  ngOnInit() {
    this.loadInitialData();
  }

  private loadInitialData(): void {
    this.isLoading.set(true);
    forkJoin({
      banks: this.bankService.getBanks(),
      meta: this.metaService.getMeta('bank'),
    }).subscribe({
      next: ({ banks, meta }) => {
        this.banks.set(banks.response);
        this.formFields = this.formFactory.enrichMetadataFields(meta.fields);
        this.columns.set(this.buildColumns(this.formFields));
        this.isLoading.set(false);
      },
      error: () => {
        this.errorMessage.set('crud.load_banks');
        this.isLoading.set(false);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Bank>[] {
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

  editBank(bank: Bank): void {
    this.openDialog(bank);
  }

  addBank(): void {
    this.openDialog();
  }

  openDialog(data?: Bank): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_bank' : 'dialogs.new_bank',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateBank(result) : this.createBank(result);
      }
    });
  }

  updateBank(bank: Bank): void {
    this.bankService.updateBank(bank.id!, bank).subscribe({
      next: (response: ApiResponse<Bank>) => {
        this.isLoading.set(false);
        this.toastService.showToast(
          response,
          environment.toastType.Success,
          {}
        );
        const updatedBank = response.response;
        this.banks.update(rows => {
          const index = rows.findIndex((acc) => acc.id === updatedBank.id);
          if (index !== -1) {
            const next = [...rows];
            next[index] = updatedBank;
            return next;
          }
          return rows;
        });
      },
      error: (error: any) => {
        console.error('Error updating account:', error.error);
        this.isLoading.set(false);
        this.toastService.showError(error);
      },
    });
  }

  createBank(bank: Bank): void {
    this.bankService.createBank(bank).subscribe({
      next: (response: ApiResponse<Bank>) => {
        this.isLoading.set(false);
        this.toastService.showToast(
          response,
          environment.toastType.Success,
          {}
        );
        const newBank = response.response;
        this.banks.update(rows => [...rows, newBank]);
      },
      error: (error: any) => {
        console.error('Error creating bank:', error.error);
        this.isLoading.set(false);
        this.errorMessage.set('crud.create_bank');
        this.toastService.showError(error);
      },
    });
  }
}