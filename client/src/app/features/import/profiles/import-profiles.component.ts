import { TranslateService } from '@ngx-translate/core';
import { inject, Component, OnInit, ChangeDetectionStrategy, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { ImportProfileBase as ImportProfile } from '@app/models/import/import-profileBase';
import { ImportOriginBase as ImportOrigin } from '@app/models/import/import-originBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import {
  ImportProfilesService,
  ImportOriginsService,
  ImportProfileCreate,
  ImportProfileUpdate,
} from '@import_services/import-profiles.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { environment } from '@env/environment';
import { MetaService } from '@core_services/meta.service';
import { forkJoin } from 'rxjs';

@Component({
  selector: 'app-import-profiles',
  imports: [DataTableComponent],
  templateUrl: './import-profiles.component.html',
  styleUrls: ['./import-profiles.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ImportProfilesComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  readonly profiles = signal<ImportProfile[]>([]);
  origins: ImportOrigin[] = [];
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  isFormValid = false;
  readonly columns = signal<DataTableColumn<ImportProfile>[]>([]);

  constructor(
    private importProfilesService: ImportProfilesService,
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
      profiles: this.importProfilesService.getProfiles(),
      origins: this.importOriginsService.getOrigins(),
      meta: this.metaService.getMeta('import-profile'),
    }).subscribe({
      next: ({ profiles, origins, meta }) => {
        this.profiles.set(profiles.response);
        this.origins = origins.response;
        this.formFields = this.formFactory.enrichMetadataFields(meta.fields, {
          origin: this.origins.map((origin) => ({
            value: origin.id,
            label: origin.name,
          })),
          origin_id: this.origins.map((origin) => ({
            value: origin.id,
            label: origin.name,
          })),
        }).map((field) =>
          field.key === 'columns'
            ? { ...field, type: 'text', label: 'labels.column_mappings' }
            : field,
        );

        this.columns.set(this.buildColumns(this.formFields));
        this.enrichColumns();

        this.isLoading.set(false);
      },
      error: (err: any) => {
        this.errorMessage.set('crud.load_data');
        this.isLoading.set(false);
      },
    });
  }

  private enrichColumns() {
    const current = this.columns();
    if (!current || current.length === 0) return;
    const selectOptionsMap = Object.fromEntries(
      this.formFields
        .filter((field) => field.type === 'select' && field.options?.length)
        .map((field) => [field.key, field.options ?? []]),
    ) as Record<string, { value: string | number; label: string }[]>;

    this.columns.set(current.map((col) => {
      if (col.field === 'origin_id') {
        return {
          ...col,
          formatter: (value: unknown) => this.getOriginName(value as number),
        };
      }
      if (col.field === 'columns') {
        return {
          ...col,
          header: 'labels.mappings',
          formatter: (value: any) => this.getColumnsPreview(value),
        };
      }
      if (col.field.endsWith('_id') && selectOptionsMap[col.field]) {
        return {
          ...col,
          formatter: (value: unknown) =>
            selectOptionsMap[col.field].find((opt) => opt.value === value)?.label ??
            String(value ?? '—'),
        };
      }
      return col;
    }));
  }

  getOriginName(originId: number): string {
    const origin = this.origins.find(o => o.id === originId);
    return origin ? origin.name : 'Unknown';
  }

  editProfile(profile: ImportProfile): void {
    this.openDialog(profile);
  }

  addProfile(): void {
    this.openDialog();
  }

  openDialog(data?: ImportProfile): void {
    const isEditing = !!data?.id;
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      width: '800px',
      data: {
        title: data ? 'dialogs.edit_profile' : 'dialogs.new_profile',
        fields: this.formFields,
        initialData: data
          ? {
              ...data,
              columns: typeof data.columns === 'string'
                ? JSON.parse(data.columns || '{}')
                : (data.columns ?? {}),
            }
          : { columns: {} },
      },
    });

    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        isEditing ? this.updateProfile(data!.id, result) : this.createProfile(result);
      }
    });
  }

  private toProfilePayload(profile: Partial<ImportProfile>): ImportProfileCreate | null {
    const parsedColumns = this.parseColumns(profile.columns);
    if (parsedColumns === null) {
      return null;
    }

    const payload: ImportProfileCreate = {
      origin_id: Number(profile.origin_id),
      name: profile.name ?? '',
      header_row_guess: profile.header_row_guess ?? 1,
      columns: parsedColumns,
      active: profile.active ?? true,
    };

    // Solo incluir file_type si existe
    if (profile['file_type']) {
      (payload as any)['file_type'] = profile['file_type'];
    }

    return payload;
  }

  createProfile(profile: Partial<ImportProfile>): void {
    const payload = this.toProfilePayload(profile);
    if (!payload) return;

    this.importProfilesService.createProfile(payload).subscribe({
      next: (response) => {
        this.toastService.showToast(response, environment.toastType.Success);
        this.loadInitialData();
      },
      error: (error) => {
        this.toastService.showError(error);
      }
    });
  }

  updateProfile(id: number, profile: Partial<ImportProfile>): void {
    const payload = this.toProfilePayload(profile);
    if (!payload) return;

    const updatePayload: ImportProfileUpdate = payload;
    this.importProfilesService.updateProfile(id, updatePayload).subscribe({
      next: (response) => {
        this.toastService.showToast(response, environment.toastType.Success);
        this.loadInitialData();
      },
      error: (error) => {
        this.toastService.showError(error);
      }
    });
  }

  deleteProfile(profile: ImportProfile): void {
    if (confirm(this.translate.instant('confirm.delete_profile'))) {
      this.importProfilesService.deleteProfile(profile.id).subscribe({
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

  private getColumnsPreview(value: unknown): string {
    const columns = this.parseColumns(value, false);
    if (!columns) return 'validation.format';
    const keys = Object.keys(columns);
    if (!keys.length) return 'excel_import.no_mappings';

    return keys.slice(0, 4).join(', ');
  }

  private parseColumns(
    value: unknown,
    showError = true,
  ): Record<string, string[]> | null {
    try {
      // Si está vacío, retornar un objeto vacío
      if (!value || (typeof value === 'string' && value.trim() === '')) {
        return {};
      }

      const parsed =
        typeof value === 'string'
          ? JSON.parse(value)
          : (value ?? {});

      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        throw new Error('Columns must be a JSON object');
      }

      return Object.fromEntries(
        Object.entries(parsed as Record<string, unknown>).map(([key, aliases]) => [
          key,
          Array.isArray(aliases) ? aliases.map((item) => String(item)) : [],
        ]),
      );
    } catch (error) {
      if (showError) {
        this.toastService.error('excel_import.invalid_columns', { example: '{ "date": ["fecha"] }' });
      }
      return null;
    }
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<ImportProfile>[] {
    return fields.map(field => ({
      field: field.key,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
    }));
  }

  private columnType(field: FormFieldConfig): DataTableColumn<ImportProfile>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}