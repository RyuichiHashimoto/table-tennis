import { Injectable } from '@angular/core';

const DISPLAY_MS = 2000;

/** 操作の結果を画面下に短く出す。表示には、AppComponent に置いた ui-toast を使う。 */
@Injectable({ providedIn: 'root' })
export class ToastService {
  message = '';
  visible = false;
  private timer?: ReturnType<typeof setTimeout>;

  /** 表示中に呼ぶと、文言を差し替えて表示時間を延ばす。 */
  show(message: string): void {
    clearTimeout(this.timer);
    this.message = message;
    this.visible = true;
    // 消えていく間も文字が残るよう、message は空にしない
    this.timer = setTimeout(() => (this.visible = false), DISPLAY_MS);
  }
}
