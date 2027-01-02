import { fakeAsync, flushMicrotasks, TestBed } from '@angular/core/testing';
import { provideTranslateService } from '@ngx-translate/core';
import { SearchableSelectCellEditorComponent } from './searchable-select-cell-editor.component';

describe('SearchableSelectCellEditorComponent', () => {
  let editor: SearchableSelectCellEditorComponent<unknown>;

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [SearchableSelectCellEditorComponent],
      providers: [provideTranslateService()],
    });
    editor = TestBed.createComponent(SearchableSelectCellEditorComponent).componentInstance;
  });

  it('commits a replacement after the selected value has propagated', fakeAsync(() => {
    const stopEditing = jasmine.createSpy('stopEditing');
    editor.editorParams = {
      options: [],
      bindLabel: 'name',
      bindValue: 'id',
      multiple: false,
      stopEditing,
    };
    editor.value = 1;

    editor.onValueChange({ id: 2, name: 'Nueva categoría' });

    expect(editor.getValue()).toBe(2);
    expect(stopEditing).not.toHaveBeenCalled();

    flushMicrotasks();

    expect(stopEditing).toHaveBeenCalledOnceWith();
  }));

  it('keeps editing open for multiple selections', () => {
    const stopEditing = jasmine.createSpy('stopEditing');
    editor.editorParams = {
      options: [],
      bindLabel: 'name',
      bindValue: 'id',
      multiple: true,
      stopEditing,
    };

    editor.onValueChange([7, 8]);

    expect(editor.getValue()).toEqual([7, 8]);
    expect(stopEditing).not.toHaveBeenCalled();
  });
});
