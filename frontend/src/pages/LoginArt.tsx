import { useEffect, useRef } from 'react';
import { startScene } from './loginScene';

export function LoginArt() {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (!canvas.current || !window.ResizeObserver || !window.Path2D) return;
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const scene = startScene(canvas.current);
    const sync = () => scene.pause(motion.matches);
    sync();
    motion.addEventListener('change', sync);
    return () => {
      motion.removeEventListener('change', sync);
      scene.destroy();
    };
  }, []);

  return (
    <canvas ref={canvas} className="login-art" tabIndex={0}
      aria-label="Летающие предметы. Стрелки влево и вправо выбирают предмет, пробел подбрасывает его. Клавиша P ставит анимацию на паузу и возобновляет её." />
  );
}
