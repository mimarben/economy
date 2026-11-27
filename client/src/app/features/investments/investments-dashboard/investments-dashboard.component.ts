import { Component, OnInit, computed, inject, signal, effect, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { TranslateModule } from '@ngx-translate/core';
import { MATERIAL_IMPORTS } from '@app/utils/material.imports';
import { MatTableModule, MatTableDataSource } from '@angular/material/table';
import { MatPaginator, MatPaginatorModule } from '@angular/material/paginator';
import { MatSort, MatSortModule, Sort } from '@angular/material/sort';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatChipsModule } from '@angular/material/chips';
import { MatTooltipModule } from '@angular/material/tooltip';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatDialog } from '@angular/material/dialog';
import { BaseChartDirective } from 'ng2-charts';
import { ChartConfiguration } from 'chart.js';
import { ApiResponse } from '@app/models/core/APIResponse';
import {
  DashboardEntry,
  InvestmentsDashboard,
  AssetClass,
  PositionStatus,
  InstrumentSearchResult,
  SearchResponse,
  UnquotedEntry,
  CompositionItem,
  MarketHistoryPoint,
  InvestmentHistoryResponse,
  InvestmentHistoryPoint as HistoryPoint
} from '@investments_models/MarketQuotes';
import { MarketQuoteService } from '@investments_services/market-quote.service';
import {
  COMPOSITION_EDITOR_DIALOG_CONFIG,
  InvestmentCompositionEditorComponent,
} from '../investment-composition-editor/investment-composition-editor.component';

// Colores por categoría definidos una vez como tokens y reutilizados en tabla, filtros, badges y gráficos
export const CATEGORY_COLORS: Record<AssetClass, { background: string; color: string; border: string }> = {
  ETF: { background: '#E3F2FD', color: '#1565C0', border: '#90CAF9' },
  FUND: { background: '#E8F5E9', color: '#2E7D32', border: '#A5D6A7' },
  STOCK: { background: '#FFF3E0', color: '#EF6C00', border: '#FFCC80' },
  CRYPTO: { background: '#F3E5F5', color: '#7B1FA2', border: '#CE93D8' },
  BOND: { background: '#E0E0E0', color: '#424242', border: '#BDBDBD' },
  MANAGED_PORTFOLIO: { background: '#F5F5F5', color: '#757575', border: '#E0E0E0' },
  OTHER: { background: '#FAFAFA', color: '#9E9E9E', border: '#BDBDBD' }
};

export const ALL_ASSET_CLASSES: AssetClass[] = ['ETF', 'FUND', 'STOCK', 'CRYPTO', 'BOND', 'MANAGED_PORTFOLIO', 'OTHER'];

@Component({
  selector: 'app-investments-dashboard',
  standalone: true,
  imports: [
    ...MATERIAL_IMPORTS,
    CommonModule,
    TranslateModule,
    MatTableModule,
    MatPaginatorModule,
    MatSortModule,
    MatInputModule,
    MatSelectModule,
    MatFormFieldModule,
    MatChipsModule,
    MatTooltipModule,
    MatIconModule,
    MatButtonModule,
    BaseChartDirective
  ],
  templateUrl: './investments-dashboard.component.html',
  styleUrl: './investments-dashboard.component.css'
})
export class InvestmentsDashboardComponent implements OnInit {
  private marketQuoteService = inject(MarketQuoteService);
  private snackBar = inject<MatSnackBar | null>(MatSnackBar);
  private dialog = inject(MatDialog);

  readonly displayedColumns = [
    'expand', 'category', 'name', 'units', 'price', 'currency', 'market_value',
    'cost', 'pl', 'quote_info', 'status'
  ];

  ALL_ASSET_CLASSES = ALL_ASSET_CLASSES;

  dashboard = signal<InvestmentsDashboard | null>(null);
  isLoading = signal(false);
  isRefreshing = signal(false);
  errorMessage = signal('');
  historyCharts = signal<Record<number, ChartConfiguration<'line'>>>({});

  // Filtros y búsqueda
  searchQuery = signal('');
  selectedCategory = signal<string | 'ALL' | null>('ALL');
  selectedStatus = signal<PositionStatus | 'ALL' | null>('ALL');
  showClosedPositions = signal(false);

  // Filtro computed para decidir qué vista mostrar
  showHistoricalView = computed(() => this.showClosedPositions());

  entries = computed<DashboardEntry[]>(() => this.dashboard()?.entries ?? []);

  // Posiciones sin ISIN (carteras gestionadas, cripto): valoración manual
  unquotedEntries = computed<UnquotedEntry[]>(() => {
    const data = this.dashboard();
    if (!data || !data.unquoted_entries) return [];
    return data.unquoted_entries;
  });
  hasUnquoted = computed(() => this.unquotedEntries().length > 0);

  readonly unquotedColumns = ['expand', 'name', 'units', 'value', 'cost', 'pl', 'currency', 'updated'];

  // Filas de detalle expandibles (composición subyacente, si existe)
  private expandedKeys = signal<Set<string>>(new Set());

  hasComposition(entry: DashboardEntry | UnquotedEntry): boolean {
    return (entry.composition?.length ?? 0) > 0;
  }

  entryKey(entry: DashboardEntry | UnquotedEntry): string {
    return `inv-${entry.investment_id}`;
  }

  isExpanded(key: string): boolean {
    return this.expandedKeys().has(key);
  }

  toggleExpand(key: string): void {
    const current = new Set(this.expandedKeys());
    if (current.has(key)) {
      current.delete(key);
    } else {
      current.add(key);
    }
    this.expandedKeys.set(current);
  }

  /** Fila de detalle visible solo cuando la entrada está expandida. */
  isDetailRow = (row: DashboardEntry | UnquotedEntry): boolean =>
    this.hasComposition(row) && this.isExpanded(this.entryKey(row));

  /** Clase de activo válida para el badge de un componente de composición. */
  compositionCategory(item: CompositionItem): AssetClass | null {
    const value = item.asset_class as AssetClass | undefined;
    return value && ALL_ASSET_CLASSES.includes(value) ? value : null;
  }

  /** Valor total = valor de mercado (donde hay cotización) + valoración manual del resto. */
  totalValuedValue = computed<number | null>(() => {
    const data = this.dashboard();
    if (!data) return null;
    const market = data.total_market_value ?? null;
    const reported = data.total_reported_value ?? null;
    if (market === null && reported === null) return null;
    return (market ?? 0) + (reported ?? 0);
  });

  /** P/L total = P/L de mercado + P/L de valoraciones manuales. */
  totalValuedPl = computed<number | null>(() => {
    const data = this.dashboard();
    if (!data) return null;
    const market = data.total_unrealized_pl ?? null;
    const reported = data.total_reported_pl ?? null;
    if (market === null && reported === null) return null;
    return (market ?? 0) + (reported ?? 0);
  });

  totalPositions = computed(() => this.entries().length + this.unquotedEntries().length);
  categoryOptions = computed(() =>
    [...new Set(this.entries().map(entry => entry.category_name).filter(Boolean) as string[])]
      .sort((a, b) => a.localeCompare(b))
  );
  currencyTotals = computed(() =>
    Object.entries(this.dashboard()?.totals_by_currency ?? {})
  );

  // DataSource para la tabla con paginación y ordenación
  dataSource = signal<MatTableDataSource<DashboardEntry>>(new MatTableDataSource<DashboardEntry>([]));

  // Computed para entradas filtradas
  filteredEntries = computed<DashboardEntry[]>(() => {
    let filtered = this.entries();

    // Aplicar búsqueda por texto
    const query = this.searchQuery().toLowerCase();
    if (query) {
      filtered = filtered.filter(entry => {
        const name = (entry.name || '').toLowerCase();
        const isin = (entry.isin || '').toLowerCase();
        const symbol = (entry.symbol || '').toLowerCase();
        const category = (entry.category_name || '').toLowerCase();
        const assetClass = (entry.asset_class || '').toLowerCase();
        const compositionMatch = (entry.composition ?? []).some(item =>
          (item.name || '').toLowerCase().includes(query) ||
          (item.isin || '').toLowerCase().includes(query)
        );
        return name.includes(query) || isin.includes(query) || symbol.includes(query) ||
               category.includes(query) || assetClass.includes(query) || compositionMatch;
      });
    }

    // Aplicar filtro por categoría
    const category = this.selectedCategory();
    if (category && category !== 'ALL') {
      filtered = filtered.filter(entry => entry.category_name === category);
    }

    // Aplicar filtro por estado
    const status = this.selectedStatus();
    if (status && status !== 'ALL') {
      filtered = filtered.filter(entry => entry.position_status === status);
    }

    // Si no está mostrando histórico, ocultar cerradas
    if (!this.showClosedPositions()) {
      filtered = filtered.filter(entry => entry.position_status !== 'CLOSED');
    }

    return filtered;
  });

  // Effect para actualizar el dataSource cuando cambia filteredEntries
  private updateEffect = effect(() => {
    // No actualizar si estamos cargando
    if (this.isLoading()) {
      return;
    }
    const entries = this.filteredEntries();
    const dataSource = new MatTableDataSource<DashboardEntry>(entries);
    this.dataSource.set(dataSource);
  });

  ngOnInit(): void {
    this.load();
  }

  load(forceRefresh = false): void {
    if (forceRefresh) {
      this.isRefreshing.set(true);
    } else {
      this.isLoading.set(true);
    }
    this.errorMessage.set('');

    this.marketQuoteService.getDashboard(forceRefresh).subscribe({
      next: (response: ApiResponse<InvestmentsDashboard>) => {
        this.dashboard.set(response.response);
        this.isLoading.set(false);
        this.isRefreshing.set(false);
        // El effect se encarga de actualizar el dataSource automáticamente
      },
      error: () => {
        this.errorMessage.set('Error loading market dashboard');
        this.isLoading.set(false);
        this.isRefreshing.set(false);
      },
    });
  }

  refresh(): void {
    this.load(true);
  }

  syncValuation(entry: DashboardEntry): void {
    this.marketQuoteService.syncInvestmentValuation(entry.investment_id).subscribe({
      next: () => {
        this.showSnackbar('Valoración actualizada sin modificar históricos anteriores');
        this.load();
      },
      error: error => this.showSnackbar(error.error?.detail ?? 'No se pudo sincronizar la valoración'),
    });
  }

  // Método para mostrar un mensaje en el snack bar
  showSnackbar(message: string, action: string = 'Cerrar'): void {
    this.snackBar?.open(message, action, {
      duration: 3000,
      horizontalPosition: 'center',
      verticalPosition: 'bottom',
    });
  }

  displayName(entry: DashboardEntry): string {
    return entry.name || entry.symbol || entry.isin || '—';
  }

  // Obtener categoría real (prioridad a asset_class si no hay category)
  getCategory(entry: DashboardEntry): AssetClass | null {
    return entry.asset_class || null;
  }

  // Obtener color por categoría
  getCategoryColor(category: AssetClass | null): { background: string; color: string; border: string } {
    if (!category) {
      return CATEGORY_COLORS.OTHER;
    }
    return CATEGORY_COLORS[category] || CATEGORY_COLORS.OTHER;
  }

  // Obtener etiqueta de categoría
  getCategoryLabel(category: AssetClass | null): string {
    if (!category) {
      return 'OTRO';
    }
    const labels: Record<AssetClass, string> = {
      ETF: 'ETF',
      FUND: 'FONDO',
      STOCK: 'ACCIONES',
      CRYPTO: 'CRYPTO',
      BOND: 'BONO',
      MANAGED_PORTFOLIO: 'CARTERA GESTIONADA',
      OTHER: 'OTRO'
    };
    return labels[category] || category;
  }

  // Monedas no ISO 4217 (todas las cripto) — formatear con precisión completa
  private static readonly CRYPTO_CURRENCIES = new Set([
    'BTC', 'ETH', 'USDC', 'DOGE', 'LTC', 'XRP', 'XLM',
    'ADA', 'DOT', 'SOL', 'SHIB', 'TRX',
  ]);

  // Formatear moneda con el símbolo correcto
  formatCurrency(value: number | null | undefined, currency: string | null | undefined): string {
    if (value === null || value === undefined) {
      return '—';
    }
    const cur = currency || 'EUR';

    // Cripto: mostrar hasta 8 decimales (sin ceros a la derecha)
    if (InvestmentsDashboardComponent.CRYPTO_CURRENCIES.has(cur)) {
      return `${InvestmentsDashboardComponent.formatCrypto(value)} ${cur}`;
    }

    // Fiat (EUR/USD/JPY…): usar Intl.NumberFormat estándar
    try {
      const formatter = new Intl.NumberFormat('es-ES', {
        style: 'currency',
        currency: cur,
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
      return formatter.format(value);
    } catch {
      // Fallback si la moneda no es válida
      const symbol = cur === 'EUR' ? '€' : cur;
      return `${value.toFixed(2)} ${symbol}`;
    }
  }

  /**
   * Mostrar hasta 8 decimales para cripto, eliminando ceros a la derecha
   * pero manteniendo al menos 2 decimales significativos.
   * Ej: 0.30329060 → "0.3032906" | 0.30000000 → "0.3" | 0.00005600 → "0.000056"
   */
  private static formatCrypto(value: number): string {
    // Convertir a string con 8 decimales fijos y luego limpiar ceros sobrantes
    let s = value.toFixed(8);
    // Quitar ceros a la derecha (pero mantener al menos 1 decimal)
    s = s.replace(/0+$/, '');
    // Si solo queda el punto (ej: "0.") → mostrar "0"
    if (s.endsWith('.')) s = s.slice(0, -1);
    return s;
  }

  /** Formatear cantidad (units): hasta 8 decimales para cripto, natural para fiat */
  formatUnits(value: number | null | undefined, currency: string | null | undefined): string {
    if (value === null || value === undefined) return '—';
    const cur = currency || 'EUR';
    if (InvestmentsDashboardComponent.CRYPTO_CURRENCIES.has(cur)) {
      return InvestmentsDashboardComponent.formatCrypto(value);
    }
    // Fiat: mantissa natural sin trailing zeros
    return String(value);
  }

  /** Formatear precio: hasta 8 decimales para cripto, 2 para fiat */
  formatPrice(value: number | null | undefined, currency: string | null | undefined): string {
    if (value === null || value === undefined) return '—';
    const cur = currency || 'EUR';
    if (InvestmentsDashboardComponent.CRYPTO_CURRENCIES.has(cur)) {
      return InvestmentsDashboardComponent.formatCrypto(value);
    }
    return value.toFixed(2);
  }

  formatPercentage(value: number | null | undefined): string {
    if (value === null || value === undefined) {
      return '—';
    }
    return `${value.toFixed(2)}%`;
  }

  changeClass(pct: number | null | undefined): string {
    if (pct === null || pct === undefined) return 'change-flat';
    if (pct > 0) return 'change-up';
    if (pct < 0) return 'change-down';
    return 'change-flat';
  }

  changeIcon(pct: number | null | undefined): string {
    if (pct === null || pct === undefined) return 'remove';
    if (pct > 0) return 'arrow_drop_up';
    if (pct < 0) return 'arrow_drop_down';
    return 'remove';
  }

  /** Tooltip hint for partially-known units (some contributions unlogged). */
  unitsTooltip(entry: DashboardEntry): string {
    return entry.units_partial
      ? 'Algunas aportaciones de este ISIN no tienen registro de unidades: el total puede estar incompleto'
      : '';
  }

  @ViewChild(MatSort) sort!: MatSort;
  @ViewChild(MatPaginator) paginator!: MatPaginator;

  // Búsqueda universal
  searchInstruments(query: string): void {
    if (!query.trim()) {
      return;
    }

    this.marketQuoteService.searchInstruments(query).subscribe({
      next: (response: ApiResponse<SearchResponse>) => {
        if (response.response.results.length === 0) {
          this.showSnackbar('No se encontraron resultados para tu búsqueda');
          return;
        }

        if (response.response.results.length === 1) {
          // Auto-seleccionar si hay un solo resultado
          this.selectSearchResult(response.response.results[0]);
        } else {
          // Mostrar dialog de selección cuando hay varios resultados
          this.showSelectionDialog(response.response.results);
        }
      },
      error: () => {
        this.showSnackbar('Error al realizar la búsqueda');
      }
    });
  }

  onSearchInput(event: Event): void {
    const value = (event.target as HTMLInputElement).value;
    this.searchQuery.set(value);
  }

  clearSearch(): void {
    this.searchQuery.set('');
  }

  selectSearchResult(result: InstrumentSearchResult): void {
    // Aquí se implementará la lógica de selección de instrumento para crear/actualizar aportación
    // Por ahora, solo mostramos un mensaje
    this.showSnackbar(`Instrumento seleccionado: ${result.name} (${result.isin || result.symbol})`);
    // En la implementación completa, abriríamos un modal para elegir acción:
    // - Crear nueva aportación
    // - Enlazar con aportación existente
    // - Ver detalle del instrumento
  }

  showSelectionDialog(results: InstrumentSearchResult[]): void {
    // Implementación pendiente: mostrar dialog de selección cuando hay varios resultados
    this.showSnackbar(`Selecciona uno de los ${results.length} resultados encontrados`);
  }

  // Cargar gráfico de evolución del investment (padre + hijos)
  loadInvestmentHistory(entry: DashboardEntry): void {
    const end = new Date().toISOString().slice(0, 10);
    const start = new Date(Date.now() - 5 * 365 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
    this.marketQuoteService.getInvestmentHistory(entry.investment_id, start, end).subscribe({
      next: response => {
        this.setInvestmentChart(entry.investment_id, response.response);
        this.showSnackbar('Gráfico de evolución cargado');
      },
      error: () => this.showSnackbar('No se pudo cargar la evolución histórica'),
    });
  }

  // Construir gráfico con valor vs aportado para el investment y un dataset por hijo
  private setInvestmentChart(investmentId: number, history: InvestmentHistoryResponse): void {
    const parent = history.parent_points;
    if (!parent || parent.length === 0) return;

    const labels = parent.map(p => p.date.slice(0, 7)); // monthly labels
    const valueData = parent.map(p => Number(p.value ?? null));
    const contributedData = parent.map(p => Number(p.contributed));

    const datasets: ChartConfiguration<'line'>['data']['datasets'] = [];

    // Parent value line
    datasets.push({
      label: `${history.name} - Valor`,
      data: valueData,
      borderColor: '#3f51b5',
      backgroundColor: 'rgba(63, 81, 181, 0.1)',
      fill: false,
      tension: 0.25,
      pointRadius: 3,
    });

    // Contributed (cost basis) line
    datasets.push({
      label: `${history.name} - Aportado`,
      data: contributedData,
      borderColor: '#9e9e9e',
      backgroundColor: 'transparent',
      borderDash: [5, 5],
      fill: false,
      tension: 0,
      pointRadius: 2,
    });

    // Child instrument lines (price, normalized or raw)
    const colorPalette = ['#e53935', '#43a047', '#fb8c00', '#7e57c2', '#00897b', '#546e7a', '#f4511e'];
    history.children.forEach((child, idx) => {
      if (!child.points || child.points.length < 2) return;
      const childLabels = child.points.map(p => p.quoted_at.slice(0, 10));
      const childData = child.points.map(p => Number(p.price));
      const color = colorPalette[idx % colorPalette.length];
      datasets.push({
        label: `${child.name} (${child.weight}%)`,
        data: childData,
        borderColor: color,
        backgroundColor: 'transparent',
        fill: false,
        tension: 0.2,
        pointRadius: 1,
        yAxisID: 'y1',
      });
    });

    const chart: ChartConfiguration<'line'> = {
      type: 'line',
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: true, position: 'bottom' },
          title: { display: true, text: `Evolución: ${history.name}` },
        },
        scales: {
          y: {
            beginAtZero: false,
            position: 'left',
            title: { display: true, text: 'Valor (EUR)' },
          },
          y1: {
            beginAtZero: false,
            position: 'right',
            title: { display: true, text: 'Precio hijo' },
            grid: { display: false },
          },
        },
      },
    };
    this.historyCharts.update(charts => ({ ...charts, [investmentId]: chart }));
  }

  // Navegar al detalle del instrumento
  navigateToInstrumentDetail(entry: DashboardEntry): void {
    if (!entry.instrument_id) {
      this.showSnackbar(entry.isin ? `Sin instrumento enlazado: ${entry.isin}` : 'Sin información de mercado');
      return;
    }
    this.marketQuoteService.getInstrumentHistory(
      entry.instrument_id,
      new Date(Date.now() - 365 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10),
      new Date().toISOString().slice(0, 10),
      true
    ).subscribe({
      next: response => {
        this.setHistoryChart(entry.instrument_id!, response.response, entry.name);
        this.showSnackbar(`${response.response.length} cotizaciones históricas`);
      },
      error: () => this.showSnackbar('No se pudo cargar la evolución'),
    });
  }

  loadComponentHistory(item: CompositionItem): void {
    this.marketQuoteService.getInstrumentHistory(
      item.instrument_id,
      new Date(Date.now() - 365 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10),
      new Date().toISOString().slice(0, 10),
      true
    ).subscribe({
      next: response => this.setHistoryChart(item.instrument_id, response.response, item.name),
      error: () => this.showSnackbar('No se pudo cargar la evolución'),
    });
  }

  historyChart(instrumentId: number | null | undefined): ChartConfiguration<'line'> | null {
    return instrumentId ? this.historyCharts()[instrumentId] ?? null : null;
  }

  manageComposition(entry: DashboardEntry): void {
    this.dialog.open(InvestmentCompositionEditorComponent, {
      data: {
        investmentId: entry.investment_id,
        investmentName: entry.name,
      },
      ...COMPOSITION_EDITOR_DIALOG_CONFIG,
    }).afterClosed().subscribe(changed => {
      if (changed) this.load();
    });
  }

  compositionGradient(items: CompositionItem[] = []): string {
    const palette = ['#3f51b5', '#7e57c2', '#00897b', '#43a047', '#fb8c00', '#e53935', '#546e7a'];
    let cursor = 0;
    const stops = items.map((item, index) => {
      const start = cursor;
      cursor += Number(item.weight) || 0;
      return `${palette[index % palette.length]} ${start}% ${cursor}%`;
    });
    return `conic-gradient(${stops.join(', ')})`;
  }

  sortComposition(items: CompositionItem[], field: 'name' | 'weight' | 'change_pct'): CompositionItem[] {
    return (items ?? []).toSorted((a, b) => {
      if (field === 'name') return a.name.localeCompare(b.name);
      return (Number(b[field]) || 0) - (Number(a[field]) || 0);
    });
  }

  private setHistoryChart(
    instrumentId: number,
    points: MarketHistoryPoint[],
    label: string
  ): void {
    const chart: ChartConfiguration<'line'> = {
      type: 'line',
      data: {
        labels: points.map(point => point.quoted_at.slice(0, 10)),
        datasets: [{
          label,
          data: points.map(point => Number(point.price)),
          borderColor: '#3f51b5',
          backgroundColor: 'rgba(63, 81, 181, 0.12)',
          fill: true,
          tension: 0.25,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
      },
    };
    this.historyCharts.update(charts => ({ ...charts, [instrumentId]: chart }));
  }

  // Toggle para mostrar posiciones cerradas
  toggleShowClosedPositions(): void {
    this.showClosedPositions.set(!this.showClosedPositions());
  }

  // Manejar cambio de categoría
  onCategoryChange(value: string | 'ALL' | null): void {
    this.selectedCategory.set(value);
  }

  // Manejar cambio de estado
  onStatusChange(value: PositionStatus | 'ALL' | null): void {
    this.selectedStatus.set(value);
  }

  // Computed para saber si hay entradas
  hasEntries = computed(() => this.filteredEntries().length > 0);
}
