import {
  describirAvance,
  diasEntre,
  fusionarRango,
  rangoDeFechas,
} from './rango-importacion.utils';

describe('rango-importacion.utils', () => {
  describe('rangoDeFechas', () => {
    it('devuelve la más antigua y la más reciente', () => {
      expect(rangoDeFechas(['2026-03-05', '2025-12-31', '2026-11-02'])).toEqual({
        desde: '2025-12-31',
        hasta: '2026-11-02',
      });
    });

    it('recorta la hora y descarta lo que no es una fecha', () => {
      expect(
        rangoDeFechas(['2026-05-01T10:30:00.000Z', undefined, null, '', 'ayer', '2026-01-02'])
      ).toEqual({ desde: '2026-01-02', hasta: '2026-05-01' });
    });

    it('sin fechas no hay rango', () => {
      expect(rangoDeFechas([])).toBeNull();
      expect(rangoDeFechas([undefined, 'x'])).toBeNull();
    });
  });

  describe('fusionarRango', () => {
    const previo = { desde: '2025-01-01', hasta: '2026-06-30' };

    it('un archivo más reciente amplía el final', () => {
      expect(fusionarRango(previo, { desde: '2026-05-01', hasta: '2026-12-15' })).toEqual({
        desde: '2025-01-01',
        hasta: '2026-12-15',
      });
    });

    it('un archivo antiguo no hace retroceder «hasta»', () => {
      expect(fusionarRango(previo, { desde: '2023-01-01', hasta: '2024-12-31' })).toEqual({
        desde: '2023-01-01',
        hasta: '2026-06-30',
      });
    });

    it('sin importación previa, el rango es el del archivo', () => {
      expect(fusionarRango(null, { desde: '2026-01-01', hasta: '2026-02-01' })).toEqual({
        desde: '2026-01-01',
        hasta: '2026-02-01',
      });
    });

    it('un archivo sin fechas conserva lo previo (y no lo comparte por referencia)', () => {
      const r = fusionarRango(previo, null);
      expect(r).toEqual(previo);
      expect(r).not.toBe(previo);
      expect(fusionarRango(null, null)).toBeNull();
    });
  });

  describe('diasEntre', () => {
    it('cuenta días de calendario', () => {
      expect(diasEntre('2026-12-18', '2026-12-19')).toBe(1);
      expect(diasEntre('2026-12-19', '2026-12-18')).toBe(-1);
      expect(diasEntre('2026-01-01', '2026-12-31')).toBe(364);
    });

    it('no se ve afectado por el cambio de hora', () => {
      expect(diasEntre('2026-03-28', '2026-03-30')).toBe(2); // salto a horario de verano en la UE
      expect(diasEntre('2026-10-24', '2026-10-26')).toBe(2); // y vuelta al de invierno
    });
  });

  describe('describirAvance', () => {
    it('archivo más reciente', () => {
      const a = describirAvance('2026-12-01', '2026-12-19');
      expect(a.dias).toBe(18);
      expect(a.texto).toContain('18 días más allá');
    });

    it('singular', () => {
      expect(describirAvance('2026-12-18', '2026-12-19').texto).toContain('1 día más allá');
    });

    it('misma fecha', () => {
      const a = describirAvance('2026-12-01', '2026-12-01');
      expect(a.dias).toBe(0);
      expect(a.texto).toContain('misma fecha');
    });

    it('archivo anterior', () => {
      const a = describirAvance('2026-12-01', '2026-11-29');
      expect(a.dias).toBe(-2);
      expect(a.texto).toContain('termina 2 días antes');
      expect(a.texto).toContain('no cambiará');
    });
  });
});
