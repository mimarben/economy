import { ChangeDetectionStrategy, Component, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { SourceBase as Source } from '@finance_models/SourceBase';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { ApiResponse } from '@app/models/core/APIResponse';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { ToastService } from '@core_services/toast.service';
import { MetaService } from '@core_services/meta.service';
import { environment } from '@env/environment';
import { SourceService } from '@finance_services/source.service';
@Component({
  selector: 'app-sources',
  imports: [DataTableComponent],
  templateUrl: './sources.component.html',
  styleUrl: './sources.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SourcesComponent implements OnInit{
readonly sources = signal<Source[]>([]);
readonly isLoading = signal(false);
readonly errorMessage = signal('');
formFields: FormFieldConfig[]=[]
isFormValid= false
readonly columns = signal<DataTableColumn<Source>[]>([]);

constructor(
          private sourceService: SourceService,
          private dialog: MatDialog,
          private toastService: ToastService,
          private formFactory: FormFactoryService,
          private metaService: MetaService
          ){}
ngOnInit(): void {
  this.metaService.getMeta('source').subscribe(meta => {
    this.formFields = meta.fields;
    this.columns.set([
      { field: 'id', header: 'labels.id', type: 'text', sortable: true },
      ...this.buildColumns(meta.fields)
    ]);
    this.loadSources();
  });
}
private buildColumns(fields: FormFieldConfig[]): DataTableColumn<Source>[] {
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
loadSources(){
this.isLoading.set(true);
    this.sourceService.getAll().subscribe({
      next: (data: ApiResponse<Source[]>) => {
        this.sources.set(data.response);
        this.isLoading.set(false);
      },
      error: (err) => {
        this.errorMessage.set('crud.load_sources');
        this.isLoading.set(false);
      },
    });
}
editSource(source: Source): void{
    this.openDialog(source)
  }
addSource():void {
  this.openDialog();
  }
openDialog(data?: Source): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_source' : 'dialogs.new_source',
        fields: this.formFields,
        initialData: data || {},
      },
    });
    dialogRef.afterClosed().subscribe((result) => {
      console.log(result);
      if (result) {
        result.id ? this.updateSource(result) : this.createSource(result);
      }
    });
  }
  updateSource(source: Source): void {
    this.sourceService.update(source.id!, source).subscribe({
    next: (response: ApiResponse<Source>) => {
      const updated = response.response;
      this.sources.update(rows => {
        const index = rows.findIndex(h => h.id === updated.id);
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
    }
  });
  }
  createSource(source: Source): void {
    this.sourceService.create(source).subscribe({
    next: (response: ApiResponse<Source>) => {
      this.sources.update(rows => [...rows, response.response]);
      this.toastService.showToast(response, environment.toastType.Success, {});
    },
    error: (err) => {
      this.toastService.showError(err);
    }
  });
  }
}