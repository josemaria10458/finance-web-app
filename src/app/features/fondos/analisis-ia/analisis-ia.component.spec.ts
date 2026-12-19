import { ComponentFixture, TestBed } from '@angular/core/testing';
import { AnalisisIA } from '../../../core/models';
import { MercadoService } from '../../../core/services/mercado.service';
import { AnalisisIaComponent } from './analisis-ia.component';

const RESPUESTA: AnalisisIA = {
  simbolo: 'AAPL',
  nombre: 'Apple Inc.',
  modelo: 'modelo-de-prueba',
  texto: [
    '## Riesgos',
    '- **Deuda**: alta',
    '- Competencia',
    '',
    '| Año | Ventas |',
    '|---|---|',
    '| 2024 | 391 |',
    '',
    'Conclusión <b>razonable</b> ([SEC](https://sec.gov/10k)).',
  ].join('\n'),
  fuentes: [
    { titulo: 'Informe anual 10-K', url: 'https://sec.gov/10k' },
    { titulo: 'Relación con inversores', url: 'https://apple.com/ir' },
  ],
  generadoEn: '2026-12-19T10:00:00+00:00',
};

describe('AnalisisIaComponent', () => {
  let fixture: ComponentFixture<AnalisisIaComponent>;
  let llamadas: string[];
  let responder: (r: AnalisisIA) => void;
  let fallar: (e: Error) => void;

  const el = () => fixture.nativeElement as HTMLElement;
  const boton = () => el().querySelector('button') as HTMLButtonElement;
  const estabilizar = async () => {
    await fixture.whenStable();
    fixture.detectChanges();
  };

  beforeEach(async () => {
    llamadas = [];
    const servicio = {
      analizarConIA: (id: string) => {
        llamadas.push(id);
        return new Promise<AnalisisIA>((ok, ko) => {
          responder = ok;
          fallar = ko;
        });
      },
    };

    await TestBed.configureTestingModule({
      imports: [AnalisisIaComponent],
      providers: [{ provide: MercadoService, useValue: servicio }],
    }).compileComponents();

    fixture = TestBed.createComponent(AnalisisIaComponent);
    fixture.componentRef.setInput('simbolo', 'AAPL');
    fixture.detectChanges();
  });

  it('pide el análisis al abrir la ficha, sin pulsar nada', async () => {
    await estabilizar();

    expect(llamadas).toEqual(['AAPL']);
    expect(boton().disabled).toBeTrue();
    expect(boton().textContent).toContain('Analizando');

    boton().click();
    expect(llamadas.length).toBe(1);
  });

  it('pinta títulos, viñetas, tablas y enlaces, y trata el HTML como texto', async () => {
    await estabilizar();
    responder(RESPUESTA);
    await estabilizar();

    expect(el().querySelector('h4')?.textContent?.trim()).toBe('Riesgos');
    expect(el().querySelectorAll('.texto li').length).toBe(2);
    expect(el().querySelector('.texto li .neg')?.textContent).toBe('Deuda');

    const celdas = Array.from(el().querySelectorAll('.texto table th, .texto table td'));
    expect(celdas.map((c) => c.textContent?.trim())).toEqual(['Año', 'Ventas', '2024', '391']);

    expect(el().querySelector('.texto b')).toBeNull();
    const parrafo = el().querySelector('.texto p') as HTMLElement;
    expect(parrafo.textContent).toContain('<b>razonable</b>');
    expect(parrafo.textContent?.replace(/\s+/g, ' ').trim()).toContain('(SEC).');

    const enlace = parrafo.querySelector('a') as HTMLAnchorElement;
    expect(enlace.getAttribute('href')).toBe('https://sec.gov/10k');
    expect(enlace.rel).toContain('noopener');

    expect(el().textContent).toContain('modelo-de-prueba');
    expect(el().textContent).toContain('no es consejo de inversión');
    expect(boton().textContent).toContain('Ocultar');
  });

  it('pinta en gráficos los datos que llegan en JSON', async () => {
    await estabilizar();
    responder({
      ...RESPUESTA,
      texto: [
        '### 4. ANÁLISIS DE MÁRGENES',
        '```json',
        JSON.stringify({
          margenes: {
            periodos: ['2023', '2024'],
            'margen_bruto_%': [44.1, 46.2],
            'margen_neto_%': [25.3, 24],
          },
        }),
        '```',
        '```json',
        JSON.stringify({
          riesgos: [{ riesgo: 'Regulación', impacto: 'Alto' }],
        }),
        '```',
      ].join('\n'),
    });
    await estabilizar();

    expect(el().querySelectorAll('app-graficos-ia canvas').length).toBe(1);
    expect(el().querySelector('app-chart-panel h3')?.textContent).toContain('Márgenes (%)');
    // Los datos del gráfico también están en tabla, y los riesgos son una tabla.
    expect(el().querySelector('app-graficos-ia details summary')?.textContent).toContain(
      'Ver los datos'
    );
    const textoTablas = Array.from(el().querySelectorAll('app-graficos-ia'))
      .map((g) => g.textContent)
      .join(' ');
    expect(textoTablas).toContain('Margen bruto (%)');
    expect(textoTablas).toContain('44,1 %');
    expect(textoTablas).toContain('Regulación');
    // El JSON no se enseña como texto.
    expect(el().querySelector('.texto')?.textContent).not.toContain('"margenes"');
  });

  it('lista las fuentes consultadas como enlaces', async () => {
    await estabilizar();
    responder(RESPUESTA);
    await estabilizar();

    expect(el().querySelector('.fuentes summary')?.textContent).toContain('(2)');
    const enlaces = Array.from(el().querySelectorAll('.fuentes a')) as HTMLAnchorElement[];
    expect(enlaces.map((a) => a.getAttribute('href'))).toEqual([
      'https://sec.gov/10k',
      'https://apple.com/ir',
    ]);
  });

  it('enseña el motivo del error y deja reintentar', async () => {
    await estabilizar();
    fallar(new Error('El análisis con ChatGPT no está configurado en el servidor.'));
    await estabilizar();

    expect(el().querySelector('.estado.error')?.textContent).toContain('no está configurado');
    expect(boton().disabled).toBeFalse();
    expect(boton().textContent).toContain('Reintentar');

    boton().click();
    await estabilizar();
    expect(llamadas).toEqual(['AAPL', 'AAPL']);
  });

  it('pide el análisis de la nueva acción y descarta el de la anterior', async () => {
    await estabilizar();
    responder(RESPUESTA);
    await estabilizar();
    expect(el().querySelector('.texto')).not.toBeNull();

    fixture.componentRef.setInput('simbolo', 'MSFT');
    await estabilizar();

    expect(llamadas).toEqual(['AAPL', 'MSFT']);
    expect(el().querySelector('.texto')).toBeNull();
    expect(boton().textContent).toContain('Analizando');
  });

  it('ignora una respuesta tardía de la acción anterior', async () => {
    await estabilizar();
    const tardia = responder;

    fixture.componentRef.setInput('simbolo', 'MSFT');
    await estabilizar();
    tardia(RESPUESTA);
    await estabilizar();

    expect(el().querySelector('.texto')).toBeNull();
    expect(boton().textContent).toContain('Analizando');
  });
});
