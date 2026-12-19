import { registerLocaleData } from '@angular/common';
import localeEs from '@angular/common/locales/es';
import { signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ResumenImportacion } from '../../core/models';
import { CategoriasConfigService } from '../../core/services/categorias-config.service';
import { ImportPreview, ImportResult, ImportService } from '../../core/services/import.service';
import { ImportarComponent } from './importar.component';

registerLocaleData(localeEs);

function preview(fechas: string[]): ImportPreview {
  return {
    gastos: fechas.map((fecha) => ({ fecha, descripcion: 'x', importe: 1, categoria: 'Otros' })),
    ingresos: [],
    operaciones: [],
    issues: [],
    source: 'excel',
    fileName: 'nuevo.xlsx',
  } as unknown as ImportPreview;
}

describe('ImportarComponent · última importación', () => {
  let fixture: ComponentFixture<ImportarComponent>;
  let componente: ImportarComponent;
  const ultima = signal<ResumenImportacion | null>(null);

  const el = () => fixture.nativeElement as HTMLElement;
  const texto = (selector: string) =>
    el().querySelector(selector)?.textContent?.replace(/\s+/g, ' ').trim() ?? null;

  beforeEach(async () => {
    ultima.set(null);
    await TestBed.configureTestingModule({
      imports: [ImportarComponent],
      providers: [
        { provide: ImportService, useValue: { ultimaImportacion: ultima.asReadonly() } },
        { provide: CategoriasConfigService, useValue: { divisa: signal('EUR') } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(ImportarComponent);
    componente = fixture.componentInstance;
  });

  it('al entrar dice hasta qué fecha llegan los datos importados, cuándo y con qué archivo', () => {
    ultima.set({
      desde: '2025-01-03',
      hasta: '2026-11-30',
      importadoEl: '2026-12-02T09:15:00.000Z',
      fileName: 'trade-republic.csv',
    });
    fixture.detectChanges();

    expect(texto('.rango-last .rango-label')).toBe('Tus datos importados llegan hasta el');
    expect(texto('.rango-last .rango-hasta')).toBe('30 de noviembre de 2026');
    expect(texto('.rango-last .rango-meta')).toContain('trade-republic.csv');
    expect(texto('.rango-last .rango-meta')).toContain('importado el 02/12/2026');
  });

  it('sin registro de importación lo deduce de los datos y lo dice', () => {
    ultima.set({ desde: '2025-01-03', hasta: '2026-11-30', deducida: true });
    fixture.detectChanges();

    expect(texto('.rango-last .rango-label')).toBe('Tus datos llegan hasta el');
    expect(texto('.rango-last .rango-meta')).toContain('calculado con los movimientos');
    expect(texto('.rango-last .rango-meta')).not.toContain('importado el');
  });

  it('sin datos ni importaciones no enseña ningún banner', () => {
    fixture.detectChanges();
    expect(el().querySelector('.rango-banner')).toBeNull();
  });

  describe('al subir un archivo', () => {
    beforeEach(() => {
      ultima.set({
        desde: '2025-01-03',
        hasta: '2026-11-30',
        importadoEl: '2026-12-02T09:15:00.000Z',
        fileName: 'trade-republic.csv',
      });
    });

    it('sigue enseñando hasta cuándo llegaba lo anterior y qué aporta el archivo nuevo', () => {
      componente.preview.set(preview(['2026-11-01', '2026-12-15']));
      fixture.detectChanges();

      expect(el().querySelector('.rango-last')).toBeNull(); // el banner de reposo se sustituye
      expect(texto('.rango-hasta')).toBe('15 de diciembre de 2026');
      expect(texto('.rango-previa')).toContain('Tu última importación llegaba hasta el 30/11/2026');
      expect(texto('.rango-previa')).toContain('importada el 02/12/2026');
      expect(texto('.rango-avance')).toContain('15 días más allá');
      expect(el().querySelector('.rango-avance')?.classList).not.toContain('sin-avance');
    });

    it('avisa si el archivo no es más reciente que lo ya importado', () => {
      componente.preview.set(preview(['2025-02-01', '2026-11-20']));
      fixture.detectChanges();

      expect(texto('.rango-avance')).toContain('termina 10 días antes');
      expect(el().querySelector('.rango-avance')?.classList).toContain('sin-avance');
    });

    it('con datos deducidos lo dice sin llamarlo «importación»', () => {
      ultima.set({ desde: '2025-01-03', hasta: '2026-11-30', deducida: true });
      componente.preview.set(preview(['2026-12-15']));
      fixture.detectChanges();

      expect(texto('.rango-previa')).toContain('Tus datos llegaban hasta el 30/11/2026');
      expect(texto('.rango-previa')).not.toContain('importación');
    });

    it('en la primera importación no hay con qué comparar', () => {
      ultima.set(null);
      componente.preview.set(preview(['2026-12-15']));
      fixture.detectChanges();

      expect(el().querySelector('.rango-previa')).toBeNull();
      expect(el().querySelector('.rango-avance')).toBeNull();
    });
  });

  it('tras importar muestra hasta cuándo llegan ahora los datos (acumulado), no solo el archivo', () => {
    // Se importó un archivo antiguo después de uno reciente: «hasta» no retrocede.
    ultima.set({ desde: '2023-01-01', hasta: '2026-11-30', importadoEl: '2026-12-19T10:00:00.000Z', fileName: 'viejo.csv' });
    componente.result.set({
      gastos: 3,
      ingresos: 0,
      operaciones: 0,
      omitidos: 0,
      issues: [],
      rango: { desde: '2023-01-01', hasta: '2024-12-31' },
    } as ImportResult);
    fixture.detectChanges();

    expect(texto('.rango-done .rango-hasta')).toBe('30 de noviembre de 2026');
    expect(texto('.rango-done .rango-meta')).toContain('Este archivo: del 01/01/2023 al 31/12/2024');
  });
});
