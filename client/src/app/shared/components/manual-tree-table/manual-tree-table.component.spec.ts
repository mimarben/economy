import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ManualTreeTableComponent } from './manual-tree-table.component';
import { TranslateModule } from '@ngx-translate/core';
import { ColDef } from 'ag-grid-community';

describe('ManualTreeTableComponent', () => {
  let component: ManualTreeTableComponent<any>;
  let fixture: ComponentFixture<ManualTreeTableComponent<any>>;

  const members = [
    { id: 1, name: 'Zoe', householdId: 20 },
    { id: 2, name: 'Ana', householdId: 10 },
    { id: 3, name: 'Luis', householdId: 20 },
  ];

  const columnDefs: ColDef<any>[] = [
    { field: 'name', headerName: 'Name', sortable: true },
    { field: 'householdId', headerName: 'Household', sortable: true },
  ];

  const config = {
    getId: (row: any) => row.id,
    groupBy: (row: any) => row.householdId,
    groupLabel: (key: number) => `Household ${key}`,
  };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [
        ManualTreeTableComponent,
        TranslateModule.forRoot(),
      ],
    }).compileComponents();
  });

  beforeEach(() => {
    fixture = TestBed.createComponent(ManualTreeTableComponent);
    component = fixture.componentInstance;
    // Usamos los setters de los inputs en lugar de asignación directa
    component.data.set(members);
    component.columnDefs.set(columnDefs);
    component.treeConfig.set(config);
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('should create tree structure from group config', () => {
    expect(component.roots).toBeDefined();
    expect(component.roots().length).toBe(2); // Two households
  });

  it('should sort groups alphabetically', () => {
    expect(component.sortedRoots()[0].label).toBe('Household 10');
    expect(component.sortedRoots()[1].label).toBe('Household 20');
  });

  it('should filter rows and keep ancestors expanded', () => {
    component.searchQuery.set('Luis');
    fixture.detectChanges();

    expect(component.filteredTree().matchingRows).toBe(1);
    // The household group should be expanded to show the matching member
    const expandedIds = component.filteredTree().expandedIds;
    expect(expandedIds.size).toBeGreaterThan(0);
  });

  it('should expand all nodes', () => {
    component.expandAll();
    expect(component.expandedIds().size).toBeGreaterThan(0);
  });

  it('should collapse all nodes', () => {
    component.expandAll();
    component.collapseAll();
    expect(component.expandedIds().size).toBe(0);
  });

  it('should emit filtered rows change', () => {
    const spy = jasmine.createSpy();
    component.filteredRowsChange.subscribe(spy);
    component.searchQuery.set('Ana');
    fixture.detectChanges();

    expect(spy).toHaveBeenCalled();
  });
});
