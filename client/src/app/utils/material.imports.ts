import { Provider, inject } from '@angular/core';
import { DateAdapter, MAT_DATE_LOCALE, provideNativeDateAdapter } from '@angular/material/core';
import { MatBadgeModule } from '@angular/material/badge';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatCardModule } from '@angular/material/card';
import { MatChipsModule } from '@angular/material/chips';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDatepickerIntl, MatDatepickerModule } from '@angular/material/datepicker';
import { MatDialogModule } from '@angular/material/dialog';
import { MatDividerModule } from '@angular/material/divider';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatGridListModule } from '@angular/material/grid-list';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatListModule } from '@angular/material/list';
import { MatMenuModule } from '@angular/material/menu';
import { MatPaginatorIntl, MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatSelectModule } from '@angular/material/select';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatSortModule } from '@angular/material/sort';
import { MatTableModule } from '@angular/material/table';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslateService } from '@ngx-translate/core';

import { environment } from '@env/environment';

export const MATERIAL_IMPORTS = [
  MatButtonModule,
  MatButtonToggleModule,
  MatChipsModule,
  MatIconModule,
  MatMenuModule,
  MatToolbarModule,
  MatSidenavModule,
  MatListModule,
  MatDividerModule,
  MatCardModule,
  MatFormFieldModule,
  MatGridListModule,
  MatDialogModule,
  MatInputModule,
  MatCheckboxModule,
  MatDatepickerModule,
  MatExpansionModule,
  MatBadgeModule,
  MatSelectModule,
  MatProgressSpinnerModule,
  MatTooltipModule,
  MatTableModule,
  MatSortModule,
  MatPaginatorModule,
] as const;

export const provideMaterialDateConfig = (): Provider[] => [
  { provide: MAT_DATE_LOCALE, useValue: environment.locations.defaultLocation },
  ...provideNativeDateAdapter(environment.date_formats),
  { provide: MatDatepickerIntl, useFactory: localizedDatepicker },
  { provide: MatPaginatorIntl, useFactory: localizedPaginator },
];

function localizedDatepicker(): MatDatepickerIntl {
  const translate = inject(TranslateService);
  const adapter = inject(DateAdapter);
  const intl = new MatDatepickerIntl();
  translate.stream('material').subscribe((labels) => {
    intl.calendarLabel = labels.calendar;
    intl.openCalendarLabel = labels.open_calendar;
    intl.closeCalendarLabel = labels.close_calendar;
    intl.prevMonthLabel = labels.previous_month;
    intl.nextMonthLabel = labels.next_month;
    intl.prevYearLabel = labels.previous_year;
    intl.nextYearLabel = labels.next_year;
    intl.prevMultiYearLabel = labels.previous_multi_year;
    intl.nextMultiYearLabel = labels.next_multi_year;
    intl.switchToMonthViewLabel = labels.switch_month;
    intl.switchToMultiYearViewLabel = labels.switch_year;
    intl.startDateLabel = translate.instant('charts.start_date');
    intl.endDateLabel = translate.instant('charts.end_date');
    intl.comparisonDateLabel = labels.comparison_dates;
    adapter.setLocale(translate.getCurrentLang() === 'es' ? 'es-ES' : 'en-US');
    intl.changes.next();
  });
  return intl;
}

function localizedPaginator(): MatPaginatorIntl {
  const translate = inject(TranslateService);
  const intl = new MatPaginatorIntl();
  intl.getRangeLabel = (page, pageSize, length) => {
    const offset = page * pageSize;
    const empty = !length || !pageSize;
    return translate.instant('material.range', {
      start: empty ? 0 : offset + 1,
      end: empty ? 0 : offset < length ? Math.min(offset + pageSize, length) : offset + pageSize,
      total: Math.max(length, 0),
    });
  };
  translate.stream('material').subscribe((labels) => {
    intl.itemsPerPageLabel = labels.items_per_page;
    intl.firstPageLabel = labels.first_page;
    intl.previousPageLabel = labels.previous_page;
    intl.nextPageLabel = labels.next_page;
    intl.lastPageLabel = labels.last_page;
    intl.changes.next();
  });
  return intl;
}
