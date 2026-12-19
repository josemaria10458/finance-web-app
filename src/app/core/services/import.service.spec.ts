import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { UltimaImportacion } from '../models';
import { CategoriasConfigService } from './categorias-config.service';
import { GastosService } from './gastos.service';
import { ImportPreview, ImportService } from './import.service';
import { IngresosService } from './ingresos.service';
import { InversionesService } from './inversiones.service';
import { UltimaImportacionService } from './ultima-importacion.service';

function preview(fechas: string[], fileName = 'archivo.csv'): ImportPreview {
  return {
    gastos: fechas.map((fecha) => ({ fecha, descripcion: 'x', importe: 1 })),
    ingresos: [],
    operaciones: [],
    issues: [],
    source: 'excel',
    fileName,
  } as unknown as ImportPreview;
}

describe('ImportService · hasta cuándo llegan los datos', () => {
  const registro = signal<UltimaImportacion | null>(null);
  const gastos = signal<{ fecha: string }[]>([]);
  const ingresos = signal<{ fecha: string }[]>([]);
  const operaciones = signal<{ fechaOperacion: string; fechaVenta?: string }[]>([]);
  let guardado: UltimaImportacion[];
  let servicio: ImportService;

  beforeEach(() => {
    registro.set(null);
    gastos.set([]);
    ingresos.set([]);
    operaciones.set([]);
    guardado = [];

    const importMany = (n: number) => () => ({ importados: n, omitidos: 0 });
    TestBed.configureTestingModule({
      providers: [
        ImportService,
        { provide: GastosService, useValue: { gastos, importMany: importMany(1) } },
        { provide: IngresosService, useValue: { ingresos, importMany: importMany(0) } },
        { provide: InversionesService, useValue: { operaciones, importMany: importMany(0) } },
        { provide: CategoriasConfigService, useValue: { config: () => ({}) } },
        {
          provide: UltimaImportacionService,
          useValue: {
            ultima: registro.asReadonly(),
            save: (u: UltimaImportacion) => {
              guardado.push(u);
              registro.set(u);
            },
          },
        },
      ],
    });
    servicio = TestBed.inject(ImportService);
  });

  describe('ultimaImportacion', () => {
    it('sin registro ni datos no hay nada que enseñar', () => {
      expect(servicio.ultimaImportacion()).toBeNull();
    });

    it('con registro, manda el registro', () => {
      const r = { desde: '2025-01-01', hasta: '2026-11-30', importadoEl: '2026-12-02T10:00:00Z', fileName: 'a.csv' };
      registro.set(r);
      gastos.set([{ fecha: '2026-12-18' }]); // un gasto manual posterior no lo cambia
      expect(servicio.ultimaImportacion()).toEqual(r);
    });

    it('sin registro, lo deduce de gastos, ingresos y operaciones (compras y ventas)', () => {
      gastos.set([{ fecha: '2026-03-10' }]);
      ingresos.set([{ fecha: '2025-12-31' }]);
      operaciones.set([{ fechaOperacion: '2026-01-05', fechaVenta: '2026-09-20' }, { fechaOperacion: '2026-02-01' }]);
      expect(servicio.ultimaImportacion()).toEqual({
        desde: '2025-12-31',
        hasta: '2026-09-20',
        deducida: true,
      });
    });

    it('reacciona a los cambios', () => {
      expect(servicio.ultimaImportacion()).toBeNull();
      gastos.set([{ fecha: '2026-05-05' }]);
      expect(servicio.ultimaImportacion()?.hasta).toBe('2026-05-05');
    });
  });

  describe('commitPreview', () => {
    it('la primera importación guarda el rango del archivo con su nombre y momento', () => {
      const res = servicio.commitPreview(preview(['2026-01-10', '2026-06-30'], 'enero-junio.csv'));

      expect(res.rango).toEqual({ desde: '2026-01-10', hasta: '2026-06-30' });
      expect(guardado.length).toBe(1);
      expect(guardado[0].desde).toBe('2026-01-10');
      expect(guardado[0].hasta).toBe('2026-06-30');
      expect(guardado[0].fileName).toBe('enero-junio.csv');
      expect(Number.isNaN(Date.parse(guardado[0].importadoEl))).toBeFalse();
    });

    it('un archivo más reciente amplía el final', () => {
      servicio.commitPreview(preview(['2026-01-10', '2026-06-30']));
      servicio.commitPreview(preview(['2026-06-01', '2026-12-15'], 'segundo.csv'));

      expect(registro()?.desde).toBe('2026-01-10');
      expect(registro()?.hasta).toBe('2026-12-15');
      expect(registro()?.fileName).toBe('segundo.csv');
    });

    it('un archivo antiguo no hace retroceder «hasta», pero sí actualiza archivo y momento', () => {
      servicio.commitPreview(preview(['2026-01-10', '2026-12-15'], 'reciente.csv'));
      const res = servicio.commitPreview(preview(['2024-01-01', '2024-12-31'], 'antiguo.csv'));

      expect(registro()?.hasta).toBe('2026-12-15');
      expect(registro()?.desde).toBe('2024-01-01');
      expect(registro()?.fileName).toBe('antiguo.csv');
      // El resultado sigue contando lo que cubre ese archivo en sí.
      expect(res.rango).toEqual({ desde: '2024-01-01', hasta: '2024-12-31' });
    });

    it('un archivo sin fechas válidas no toca el registro', () => {
      servicio.commitPreview(preview(['2026-01-10', '2026-06-30']));
      const antes = registro();
      const res = servicio.commitPreview(preview([]));

      expect(res.rango).toBeNull();
      expect(registro()).toBe(antes);
      expect(guardado.length).toBe(1);
    });
  });
});
