import { TranslateService } from '@ngx-translate/core';
import { inject, Component, OnInit, ChangeDetectionStrategy, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { ImportOriginBase as ImportOrigin } from '@app/models/import/import-originBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import {
  ImportOriginsService,
  ImportOriginCreate,
  ImportOriginUpdate,
} from '@import_services/import-profiles.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { MetaService } from '@core_services/meta.service';
import { forkJoin } from 'rxjs';

@Component({
  selector: 'app-import-origins',
  imports: [DataTableComponent],
  templateUrl: './import-origins.component.html',
  styleUrls: ['./import-origins.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ImportOriginsComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  readonly origins = signal<ImportOrigin[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  isFormValid = false;

  readonly columns = signal<DataTableColumn<ImportOrigin>[]>([
    { field: 'id', header: 'labels.id', type: 'text', sortable: true },
    { field: 'code', header: 'labels.code', type: 'text', sortable: true },
    { field: 'name', header: 'labels.name', type: 'text', sortable: true },
    { field: 'active', header: 'labels.active', type: 'category', sortable: true, formatter: (v) => (v ? 'labels.yes' : 'labels.no') },
  ]);

  constructor(
    private importOriginsService: ImportOriginsService,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
  ) {}

  ngOnInit() {
    this.loadInitialData();
  }

  loadInitialData() {
    this.isLoading.set(true);
    forkJoin({
      origins: this.importOriginsService.getOrigins(),
      meta: this.metaService.getMeta('import-origin'),
    }).subscribe({
      next: ({ origins, meta }) => {
        this.origins.set(origins.response);
        this.formFields = meta.fields;

        this.columns.set(this.buildColumns(this.formFields));

        this.isLoading.set(false);
      },
      error: (err: any) => {
        this.errorMessage.set('crud.load_data');
        this.isLoading.set(false);
      },
    });
  }

  editOrigin(origin: ImportOrigin): void {
    this.openDialog(origin);
  }

  addOrigin(): void {
    this.openDialog();
  }

  openDialog(data?: ImportOrigin): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_origin' : 'dialogs.new_origin',
        fields: this.formFields,
        initialData: data || {},
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateOrigin(result.id, result) : this.createOrigin(result);
      }
    });
  }

  private toOriginPayload(origin: Partial<ImportOrigin>): ImportOriginCreate {
    return {
      code: origin.code ?? '',
      name: origin.name ?? '',
      active: origin.active ?? true,
    };
  }

  createOrigin(origin: Partial<ImportOrigin>): void {
    this.importOriginsService.createOrigin(this.toOriginPayload(origin)).subscribe({
      next: (response) => {
        this.toastService.showToast(response, environment.toastType.Success);
        this.loadInitialData();
      },
      error: (error) => {
        this.toastService.showError(error);
      }
    });
  }

  updateOrigin(id: number, origin: Partial<ImportOrigin>): void {
    const payload: ImportOriginUpdate = this.toOriginPayload(origin);
    this.importOriginsService.updateOrigin(id, payload).subscribe({
      next: (response) => {
        this.toastService.showToast(response, environment.toastType.Success);
        this.loadInitialData();
      },
      error: (error) => {
        this.toastService.showError(error);
      }
    });
  }

  deleteOrigin(origin: ImportOrigin): void {
    if (confirm(this.translate.instant('confirm.delete_origin'))) {
      this.importOriginsService.deleteOrigin(origin.id).subscribe({
        next: (response) => {
          this.toastService.showToast(response, environment.toastType.Success);
          this.loadInitialData();
        },
        error: (error) => {
          this.toastService.showError(error);
        }
      });
    }
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<ImportOrigin>[] {
    return fields.map(field => ({
      field: field.key,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
    }));
  }

  private columnType(field: FormFieldConfig): DataTableColumn<ImportOrigin>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}