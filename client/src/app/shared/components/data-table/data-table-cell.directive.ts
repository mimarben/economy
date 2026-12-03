import { Directive, TemplateRef, input } from '@angular/core';

import { DataTableCellContext } from './data-table.types';

/**
 * Declara una plantilla propia para una columna:
 *
 * ```html
 * <ng-template appDataTableCell="amount" let-row>
 *   {{ row.amount | currency:'EUR' }}
 * </ng-template>
 * ```
 */
@Directive({
  selector: 'ng-template[appDataTableCell]',
  standalone: true,
})
export class DataTableCellDirective<T = unknown> {
  readonly field = input.required<string>({ alias: 'appDataTableCell' });

  constructor(readonly template: TemplateRef<DataTableCellContext<T>>) {}
}
