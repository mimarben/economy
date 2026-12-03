import { TranslateService } from '@ngx-translate/core';
import { inject, Component, OnInit, ChangeDetectionStrategy, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { GenericDialogComponent } from '@shared/generic-dialog/generic-dialog.component';
import { DataTableComponent } from '@shared/data-table/data-table.component';
import { DataTableColumn } from '@shared/data-table/data-table.types';
import { FormFieldConfig } from '@shared/generic-form/form-config';
import { FormFactoryService } from '@app/core/factories/form-factory.service';
import { MetaService } from '@core_services/meta.service';
import { SourceRuleService, SourceRule } from '@app/services/rules/source-rule.service';
import { SourceService } from '@finance_services/source.service';

@Component({
  selector: 'app-source-rules',
  standalone: true,
  imports: [DataTableComponent],
  templateUrl: './source-rules.component.html',
  styleUrls: ['./source-rules.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SourceRulesComponent implements OnInit {
  private readonly translate = inject(TranslateService);

  readonly rules = signal<SourceRule[]>([]);
  readonly isLoading = signal(false);
  readonly errorMessage = signal('');
  formFields: FormFieldConfig[] = [];
  readonly columns = signal<DataTableColumn<SourceRule>[]>([]);

  constructor(
    private sourceRuleService: SourceRuleService,
    private sourceService: SourceService,
    private dialog: MatDialog,
    private formFactory: FormFactoryService,
    private metaService: MetaService,
  ) {}

  ngOnInit(): void {
    this.sourceService.getAll().subscribe({
      next: (resp) => {
        const sourceOptions = (resp?.response || [])
          .filter((s) => s.id !== undefined && s.id !== null)
          .map((s) => ({ value: s.id as number, label: s.name }));

        this.metaService.getMeta('source_rule').subscribe((meta) => {
          const enriched = this.formFactory.enrichMetadataFields(meta.fields, {
            source_id: sourceOptions,
          });
          this.formFields = [{ key: 'id', label: 'labels.id', type: 'number' }, ...enriched];
          this.columns.set([
            { field: 'id' as Extract<keyof SourceRule, string>, header: 'labels.id', type: 'text', sortable: true },
            ...this.buildColumns(enriched),
          ]);
          this.loadRules();
        });
      },
      error: (err: unknown) => console.error('Error loading sources:', err),
    });
  }

  loadRules(): void {
    this.isLoading.set(true);
    this.sourceRuleService.getAllRules().subscribe({
      next: (rules) => {
        this.rules.set(rules);
        this.isLoading.set(false);
      },
      error: (err: unknown) => {
        this.errorMessage.set('crud.load_rules');
        console.error('Error loading rules:', err);
        this.isLoading.set(false);
      },
    });
  }

  editRule(rule: SourceRule): void {
    this.openDialog(rule);
  }

  addRule(): void {
    this.openDialog();
  }

  deleteRule(rule: SourceRule): void {
    if (!rule.id || !confirm(this.translate.instant('confirm.delete_rule', { name: rule.name }))) return;
    this.sourceRuleService.deleteRule(rule.id).subscribe({
      next: () => {
        this.rules.update(arr => arr.filter((r) => r.id !== rule.id));
      },
      error: (err) => {
        this.errorMessage.set('crud.delete_rule');
        console.error('Error deleting rule:', err);
      },
    });
  }

  private openDialog(data?: SourceRule): void {
    const dialogRef = this.dialog.open(GenericDialogComponent, {
      data: {
        title: data ? 'dialogs.edit_source_rule' : 'dialogs.new_source_rule',
        fields: this.formFields,
        initialData: data || {},
      },
    });
    dialogRef.afterClosed().subscribe((result) => {
      if (result) {
        result.id ? this.updateRule(result) : this.createRule(result);
      }
    });
  }

  private createRule(rule: SourceRule): void {
    this.sourceRuleService.createRule(rule).subscribe({
      next: (created) => {
        this.rules.update(arr => [...arr, created]);
      },
      error: (err) => {
        this.errorMessage.set('crud.create_rule');
        console.error('Error creating rule:', err);
      },
    });
  }

  private updateRule(rule: SourceRule): void {
    this.sourceRuleService.updateRule(rule.id!, rule).subscribe({
      next: (updated) => {
        const index = this.rules().findIndex((r) => r.id === updated.id);
        if (index !== -1) {
          this.rules.update(arr => {
            const newArr = [...arr];
            newArr[index] = updated;
            return newArr;
          });
        }
      },
      error: (err) => {
        this.errorMessage.set('crud.update_rule');
        console.error('Error updating rule:', err);
      },
    });
  }

  private buildColumns(fields: FormFieldConfig[]): DataTableColumn<SourceRule>[] {
    return fields.map(field => ({
      field: field.key as Extract<keyof SourceRule, string>,
      header: field.label,
      type: this.columnType(field),
      sortable: true,
    }));
  }

  private columnType(field: FormFieldConfig): DataTableColumn<SourceRule>['type'] {
    if (field.type === 'date') return 'date';
    if (field.type === 'checkbox') return 'category';
    if (field.type === 'number') return 'text';
    if (field.type === 'select' && field.options?.length) return 'category';
    return 'text';
  }
}