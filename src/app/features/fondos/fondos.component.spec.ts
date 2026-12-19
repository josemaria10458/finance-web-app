import { registerLocaleData } from '@angular/common';
import localeEs from '@angular/common/locales/es';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { FichaInstrumento } from '../../core/models';
import { MercadoService } from '../../core/services/mercado.service';
import { FondosComponent } from './fondos.component';

// La plantilla usa `number : '…' : 'es'`; la app lo registra en `app.config.ts`.
registerLocaleData(localeEs);

/** Lo que devuelve `/instrument/{id}`; `yahoo` llega vacío si Yahoo rechaza la consulta. */
function ficha(tipoYahoo: string | null, tipoCotizacion: string | null): FichaInstrumento {
  return {
    id: 'X',
    isin: null,
    simbolo: 'X',
    cotizacion: {
      id: 'X',
      isin: null,
      simbolo: 'X',
      nombre: 'Empresa de prueba',
      precio: 100,
      precioBase: 100,
      moneda: 'USD',
      divisaBase: 'USD',
      variacionDiaPct: 1,
      tipo: tipoCotizacion,
    },
    yahoo: {
      nombre: tipoYahoo ? 'Empresa de prueba' : null,
      tipo: tipoYahoo,
      moneda: null,
      mercado: null,
      gestora: null,
      categoria: null,
      terPct: null,
      patrimonio: null,
      rentabilidadYtdPct: null,
      rentabilidad3aPct: null,
      rentabilidad5aPct: null,
      dividendoPct: null,
      beta: null,
      per: null,
      nav: null,
      sectores: null,
      principalesPosiciones: null,
      tiposActivo: null,
    },
    morningstar: {},
  } as unknown as FichaInstrumento;
}

describe('FondosComponent', () => {
  let fixture: ComponentFixture<FondosComponent>;
  let componente: FondosComponent;

  const el = () => fixture.nativeElement as HTMLElement;

  async function abrir(f: FichaInstrumento): Promise<void> {
    const nunca = () => new Promise<never>(() => undefined);
    const servicio = {
      ficha: () => Promise.resolve(f),
      historico: () => Promise.resolve({ puntos: [] }),
      // Los hijos piden sus datos al montarse; aquí solo importa que se monten.
      analizarConIA: nunca,
      valoracion: nunca,
    };
    await TestBed.configureTestingModule({
      imports: [FondosComponent],
      providers: [provideRouter([]), { provide: MercadoService, useValue: servicio }],
    }).compileComponents();

    fixture = TestBed.createComponent(FondosComponent);
    componente = fixture.componentInstance;
    fixture.detectChanges();
    await componente.abrirFicha('X');
    fixture.detectChanges();
  }

  it('ofrece análisis y valoración aunque el bloque de Yahoo venga vacío (caso Oracle)', async () => {
    await abrir(ficha(null, 'EQUITY'));

    expect(componente.tipoFicha()).toBe('EQUITY');
    expect(el().querySelector('app-analisis-ia')).not.toBeNull();
    expect(el().querySelector('app-valoracion')).not.toBeNull();
    expect(el().querySelector('.ficha .cat')?.textContent).toContain('EQUITY');
  });

  it('usa el tipo de Yahoo cuando está', async () => {
    await abrir(ficha('EQUITY', null));

    expect(el().querySelector('app-analisis-ia')).not.toBeNull();
  });

  it('no los ofrece en un ETF', async () => {
    await abrir(ficha('ETF', 'ETF'));

    expect(el().querySelector('.ficha')).not.toBeNull();
    expect(el().querySelector('app-analisis-ia')).toBeNull();
    expect(el().querySelector('app-valoracion')).toBeNull();
  });

  it('no los ofrece si no se sabe de qué tipo es', async () => {
    await abrir(ficha(null, null));

    expect(el().querySelector('app-analisis-ia')).toBeNull();
  });
});
