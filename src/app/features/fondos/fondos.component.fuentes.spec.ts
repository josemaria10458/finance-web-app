import { registerLocaleData } from '@angular/common';
import localeEs from '@angular/common/locales/es';
import {
  ComponentFixture,
  TestBed,
  fakeAsync,
  flushMicrotasks,
  tick,
} from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { FichaInstrumento } from '../../core/models';
import { MercadoService } from '../../core/services/mercado.service';
import { FondosComponent } from './fondos.component';

registerLocaleData(localeEs);

/** Ficha de un ETF abierta por símbolo, con lo que el servidor cuenta de sus fuentes. */
function ficha(extra: Partial<FichaInstrumento> = {}): FichaInstrumento {
  return {
    simbolo: 'EUNL.DE',
    isin: null,
    cotizacion: {
      id: 'EUNL.DE',
      isin: null,
      simbolo: 'EUNL.DE',
      nombre: 'iShares Core MSCI World',
      precio: 130,
      precioBase: 130,
      moneda: 'USD',
      divisaBase: 'USD',
      variacionDiaPct: 1,
      tipo: 'ETF',
    },
    yahoo: { nombre: null, tipo: 'ETF' },
    morningstar: {},
    ...extra,
  } as unknown as FichaInstrumento;
}

const pendiente = ficha({
  fuentes: { cotizacion: 'Yahoo Finance', ficha: 'Yahoo Finance', morningstar: 'pendiente' },
  avisos: ['Morningstar tarda en responder: el TER puede aparecer en unos segundos.'],
});

const completa = ficha({
  morningstar: { terPct: 0.2, categoria: 'Global Large-Cap Blend Equity' },
  fuentes: { cotizacion: 'Yahoo Finance', ficha: 'Yahoo Finance', morningstar: 'ok' },
  avisos: [],
});

describe('FondosComponent · fuentes de datos', () => {
  let fixture: ComponentFixture<FondosComponent>;
  let componente: FondosComponent;
  let fichaSpy: jasmine.Spy;
  let historicoSpy: jasmine.Spy;

  const el = () => fixture.nativeElement as HTMLElement;

  function montar(respuestas: FichaInstrumento[]): void {
    let n = 0;
    fichaSpy = jasmine
      .createSpy('ficha')
      .and.callFake(() => Promise.resolve(respuestas[Math.min(n++, respuestas.length - 1)]));
    historicoSpy = jasmine
      .createSpy('historico')
      .and.callFake(() => Promise.resolve({ puntos: [] }));
    TestBed.configureTestingModule({
      imports: [FondosComponent],
      providers: [
        provideRouter([]),
        { provide: MercadoService, useValue: { ficha: fichaSpy, historico: historicoSpy } },
      ],
    });
    fixture = TestBed.createComponent(FondosComponent);
    componente = fixture.componentInstance;
    fixture.detectChanges();
  }

  it('enseña los avisos que manda el servidor', fakeAsync(() => {
    montar([
      ficha({
        avisos: [
          'Yahoo Finance no tenía cotización de este activo: el precio viene de Börse Frankfurt.',
          'Morningstar no tiene datos de este fondo.',
        ],
        fuentes: { cotizacion: 'Börse Frankfurt', ficha: null, morningstar: 'sin datos' },
      }),
    ]);
    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();
    fixture.detectChanges();

    const avisos = Array.from(el().querySelectorAll('.avisos-ficha li')).map((li) =>
      li.textContent?.replace(/\s+/g, ' ').trim()
    );
    expect(avisos.length).toBe(2);
    expect(avisos[0]).toContain('el precio viene de Börse Frankfurt');
    expect(avisos[1]).toContain('Morningstar no tiene datos');
    expect(fichaSpy).toHaveBeenCalledTimes(1); // «sin datos» no se reintenta
  }));

  it('no pinta la lista si no hay avisos (respuestas antiguas sin el campo)', fakeAsync(() => {
    montar([ficha()]);
    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();
    fixture.detectChanges();

    expect(el().querySelector('.ficha')).not.toBeNull();
    expect(el().querySelector('.avisos-ficha')).toBeNull();
  }));

  it('avisa cuando el histórico viene de una fuente de respaldo', fakeAsync(() => {
    montar([completa]);
    historicoSpy.and.callFake(() =>
      Promise.resolve({
        puntos: [],
        fuente: 'CoinGecko',
        aviso: 'CoinGecko solo ofrece el último año de histórico.',
      })
    );
    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();
    fixture.detectChanges();

    const nota = el().textContent ?? '';
    expect(nota).toContain('Histórico de CoinGecko');
    expect(nota).toContain('solo ofrece el último año');
  }));

  it('con Morningstar pendiente vuelve a pedir la ficha hasta que llega', fakeAsync(() => {
    montar([pendiente, pendiente, completa]);
    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();
    expect(componente.terFicha()).toBeNull();

    tick(3000);
    flushMicrotasks();
    expect(fichaSpy).toHaveBeenCalledTimes(2);
    expect(componente.terFicha()).toBeNull(); // sigue pendiente

    tick(3000);
    flushMicrotasks();
    expect(fichaSpy).toHaveBeenCalledTimes(3);
    expect(componente.terFicha()).toBe(0.2);
    expect(componente.categoriaFicha()).toBe('Global Large-Cap Blend Equity');

    // Ya está completa: no se programa otro reintento.
    tick(60_000);
    flushMicrotasks();
    expect(fichaSpy).toHaveBeenCalledTimes(3);
  }));

  it('el reintento no muestra el indicador de carga', fakeAsync(() => {
    montar([pendiente, completa]);
    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();
    expect(componente.cargandoFicha()).toBeFalse();

    tick(3000);
    expect(componente.cargandoFicha()).toBeFalse();
    flushMicrotasks();
    expect(componente.cargandoFicha()).toBeFalse();
  }));

  it('no insiste para siempre', fakeAsync(() => {
    montar([pendiente]); // siempre pendiente
    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();

    tick(60_000);
    flushMicrotasks();
    // La carga inicial más cinco reintentos.
    expect(fichaSpy).toHaveBeenCalledTimes(6);
  }));

  it('deja de reintentar al cerrar la ficha', fakeAsync(() => {
    montar([pendiente]);
    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();

    componente.cerrarFicha();
    tick(60_000);
    flushMicrotasks();
    expect(fichaSpy).toHaveBeenCalledTimes(1);
  }));

  it('una respuesta tardía de una ficha anterior no pisa la actual', fakeAsync(() => {
    const otra = ficha({
      simbolo: 'VWCE.DE',
      morningstar: { terPct: 0.22 },
      fuentes: { cotizacion: 'Yahoo Finance', ficha: 'Yahoo Finance', morningstar: 'ok' },
    });
    montar([pendiente]);
    let liberarReintento: (f: FichaInstrumento) => void = () => undefined;
    let llamadasEunl = 0;
    fichaSpy.and.callFake((id: string) => {
      if (id === 'VWCE.DE') return Promise.resolve(otra);
      // La primera carga de EUNL responde enseguida; su reintento queda en vuelo.
      return ++llamadasEunl === 1
        ? Promise.resolve(pendiente)
        : new Promise<FichaInstrumento>((r) => (liberarReintento = r));
    });

    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();
    tick(3000); // salta el reintento de EUNL y se queda esperando al servidor
    expect(llamadasEunl).toBe(2);

    void componente.abrirFicha('VWCE.DE');
    flushMicrotasks();
    expect(componente.ficha()?.simbolo).toBe('VWCE.DE');

    // Ahora llega la respuesta del reintento de la ficha que ya no está abierta.
    liberarReintento(completa);
    flushMicrotasks();

    expect(componente.ficha()?.simbolo).toBe('VWCE.DE');
    expect(componente.terFicha()).toBe(0.22);
  }));

  it('cancela el reintento al destruir el componente', fakeAsync(() => {
    montar([pendiente]);
    void componente.abrirFicha('EUNL.DE');
    flushMicrotasks();

    fixture.destroy();
    tick(60_000); // sin el cancelado, fakeAsync fallaría por el temporizador vivo
    flushMicrotasks();
    expect(fichaSpy).toHaveBeenCalledTimes(1);
  }));
});
