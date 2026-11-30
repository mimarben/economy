import { TranslateService } from '@ngx-translate/core';
import { inject, Component, OnInit, ChangeDetectorRef } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { ImportOriginBase as ImportOrigin } from '@app/models/import/import-originBase';
import { GenericTableComponent, TableColumn } from '@shared/generic-table/generic-table.component';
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
  imports: [GenericTableComponent],
  templateUrl: './import-origins.component.html',
  styleUrls: ['./import-origins.component.scss'],
})
export class ImportOriginsComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  origins: ImportOrigin[] = [];
  filterValue = '';
  isLoading = false;
  errorMessage = '';
  formFields: FormFieldConfig[] = [];
  isFormValid = false;

  columns: TableColumn<ImportOrigin>[] = [
    { key: 'id', label: 'labels.id', sortable: true },
    { key: 'code', label: 'labels.code', sortable: true },
    { key: 'name', label: 'labels.name', sortable: true },
    { key: 'active', label: 'labels.active', sortable: true, formatter: (v) => (v ? 'labels.yes' : 'labels.no') },
  ];

  constructor(
    private importOriginsService: ImportOriginsService,
    private cdr: ChangeDetectorRef,
    private dialog: MatDialog,
    private toastService: ToastService,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
  ) {}

  ngOnInit() {
    this.loadInitialData();
  }

  loadInitialData() {
    this.isLoading = true;
    forkJoin({
      origins: this.importOriginsService.getOrigins(),
      meta: this.metaService.getMeta('import-origin'),
    }).subscribe({
      next: ({ origins, meta }) => {
        this.origins = origins.response;
        this.formFields = meta.fields;

        this.columns = this.formFactory.getTableColumnsFromMetadata<ImportOrigin>(
          this.formFields,
        );

        this.isLoading = false;
      },
      error: (err: any) => {
        this.errorMessage = 'crud.load_data';
        this.isLoading = false;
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
}
