import { ScrollingModule } from '@angular/cdk/scrolling';
import { CommonModule } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  forwardRef,
  input,
  model,
  signal,
  viewChild,
  inject,
} from '@angular/core';
import {
  ControlValueAccessor,
  NG_VALUE_ACCESSOR,
} from '@angular/forms';
import { MatAutocompleteTrigger } from '@angular/material/autocomplete';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatButtonModule } from '@angular/material/button';
import { MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { ordenarEs } from '@app/utils/ordenar-es';

type SortCriterion = string | ((option: unknown) => unknown) | false;

@Component({
  selector: 'app-searchable-select',
  standalone: true,
  imports: [
    CommonModule,
    ScrollingModule,
    MatAutocompleteModule,
    MatButtonModule,
    MatChipsModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    TranslateModule,
  ],
  templateUrl: './searchable-select.component.html',
  styleUrl: './searchable-select.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
  providers: [{
    provide: NG_VALUE_ACCESSOR,
    useExisting: forwardRef(() => SearchableSelectComponent),
    multi: true,
  }],
})
export class SearchableSelectComponent implements ControlValueAccessor {
  readonly options = input<readonly unknown[]>([]);
  readonly valor = model<unknown | readonly unknown[] | null>(null);
  readonly placeholder = input('');
  readonly label = input('');
  readonly inputId = input('');
  readonly describedBy = input('');
  readonly multiple = input(false);
  readonly clearable = input(true);
  readonly disabled = input(false);
  readonly loading = input(false);
  readonly required = input(false);
  readonly bindLabel = input('name');
  readonly bindValue = input('id');
  readonly sortBy = input<SortCriterion>('name');
  readonly translateLabels = input(false);
  readonly errorMessage = input('');

  readonly query = signal('');
  readonly panelOpen = signal(false);
  readonly touched = signal(false);
  readonly formDisabled = signal(false);
  readonly inputElement = viewChild<ElementRef<HTMLInputElement>>('searchInput');
  readonly autocompleteTrigger = viewChild(MatAutocompleteTrigger);
  private readonly translate = inject(TranslateService);

  readonly sortedOptions = () => {
    const options = this.options();
    const criterion = this.sortBy();
    if (criterion === false) {
      return [...options];
    }
    return ordenarEs(options, option =>
      typeof criterion === 'function'
        ? criterion(option)
        : this.propertyValue(option, criterion || this.bindLabel()),
    );
  };

  readonly filteredOptions = () => {
    const query = this.normalize(this.query().trim());
    const options = this.sortedOptions();
    if (!query) {
      return options;
    }
    return options.filter(option =>
      this.searchText(option).includes(query),
    );
  };

  private onChange: (value: unknown | readonly unknown[] | null) => void = () => {};
  private onTouched: () => void = () => {};

  writeValue(value: unknown | readonly unknown[] | null): void {
    this.valor.set(value);
    this.query.set('');
  }

  registerOnChange(fn: (value: unknown | readonly unknown[] | null) => void): void {
    this.onChange = fn;
  }

  registerOnTouched(fn: () => void): void {
    this.onTouched = fn;
  }

  setDisabledState(disabled: boolean): void {
    this.formDisabled.set(disabled);
  }

  optionLabel(option: unknown): string {
    const value = this.propertyValue(option, this.bindLabel());
    const label = value == null ? String(option ?? '') : String(value);
    return this.translateLabels() ? this.translate.instant(label) : label;
  }

  optionValue(option: unknown): unknown {
    if (typeof option !== 'object' || option === null) {
      return option;
    }
    return this.bindValue() ? this.propertyValue(option, this.bindValue()) : option;
  }

  selectedOptions(): unknown[] {
    const value = this.valor();
    const values = this.multiple()
      ? Array.isArray(value) ? value : []
      : value == null ? [] : [value];
    return values.map(selected =>
      this.options().find(option => this.valuesEqual(this.optionValue(option), selected))
        ?? selected,
    );
  }

  isSelected(option: unknown): boolean {
    return this.selectedOptions().some(selected =>
      this.valuesEqual(this.optionValue(selected), this.optionValue(option)),
    );
  }

  choose(option: unknown): void {
    if (this.multiple()) {
      const current = Array.isArray(this.valor()) ? [...this.valor() as unknown[]] : [];
      const value = this.optionValue(option);
      const next = current.some(item => this.valuesEqual(item, value))
        ? current.filter(item => !this.valuesEqual(item, value))
        : [...current, value];
      this.setValue(next);
      this.query.set('');
      queueMicrotask(() => {
        this.inputElement()?.nativeElement.focus();
        this.autocompleteTrigger()?.openPanel();
      });
      return;
    }

    this.setValue(this.optionValue(option));
    this.query.set(this.optionLabel(option));
  }

  remove(option: unknown): void {
    const value = this.optionValue(option);
    const selected = Array.isArray(this.valor()) ? this.valor() as unknown[] : [];
    this.setValue(selected.filter(item => !this.valuesEqual(item, value)));
    this.inputElement()?.nativeElement.focus();
  }

  clear(): void {
    this.setValue(this.multiple() ? [] : null);
    this.query.set('');
    this.inputElement()?.nativeElement.focus();
  }

  onInput(value: string): void {
    this.query.set(value);
  }

  onBlur(): void {
    this.touched.set(true);
    this.onTouched();
    if (!this.multiple()) {
      const selected = this.selectedOptions()[0];
      this.query.set(selected === undefined ? '' : this.optionLabel(selected));
    }
  }

  onPanelOpened(): void {
    this.panelOpen.set(true);
    const input = this.inputElement()?.nativeElement;
    input?.focus();
    input?.select();
  }

  onPanelClosed(): void {
    this.panelOpen.set(false);
  }

  focus(): void {
    this.inputElement()?.nativeElement.focus();
    this.autocompleteTrigger()?.openPanel();
  }

  highlightParts(label: string): [string, string, string] {
    const query = this.normalize(this.query().trim());
    const characters = Array.from(label);
    if (!query) {
      return [label, '', ''];
    }

    let normalized = '';
    const positions: number[] = [];
    for (let index = 0; index < characters.length; index += 1) {
      const normalizedCharacter = this.normalize(characters[index]);
      normalized += normalizedCharacter;
      for (let count = 0; count < normalizedCharacter.length; count += 1) {
        positions.push(index);
      }
    }

    const matchStart = normalized.indexOf(query);
    if (matchStart < 0) {
      return [label, '', ''];
    }
    const start = positions[matchStart] ?? 0;
    const end = (positions[matchStart + query.length - 1] ?? start) + 1;
    return [
      characters.slice(0, start).join(''),
      characters.slice(start, end).join(''),
      characters.slice(end).join(''),
    ];
  }

  get virtualScrollEnabled(): boolean {
    return this.options().length > 100;
  }

  get virtualScrollHeight(): number {
    return Math.min(320, Math.max(96, this.filteredOptions().length * 48));
  }

  private setValue(value: unknown | readonly unknown[] | null): void {
    this.valor.set(value);
    this.onChange(value);
  }

  private propertyValue(option: unknown, property: string): unknown {
    if (typeof option !== 'object' || option === null) {
      return property === 'name' || property === 'label' ? option : undefined;
    }
    return (option as Record<string, unknown>)[property];
  }

  private searchText(option: unknown): string {
    const values: string[] = [];
    const pending: unknown[] = [option];
    const visited = new WeakSet<object>();
    while (pending.length) {
      const current = pending.pop();
      if (typeof current === 'string' || typeof current === 'number' || typeof current === 'boolean') {
        values.push(String(current));
      } else if (typeof current === 'object' && current !== null && !visited.has(current)) {
        visited.add(current);
        pending.push(...Object.values(current));
      }
    }
    return this.normalize(
      [this.optionLabel(option), ...values]
        .join(' '),
    );
  }

  private valuesEqual(first: unknown, second: unknown): boolean {
    return first === second || (first != null && second != null && String(first) === String(second));
  }

  private normalize(value: string): string {
    return value
      .toLocaleLowerCase('es')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '');
  }
}
