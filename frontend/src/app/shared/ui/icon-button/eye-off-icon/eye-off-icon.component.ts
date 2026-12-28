import { Component, Input } from '@angular/core';

@Component({
  selector: 'ui-eye-off-icon',
  standalone: true,
  imports: [],
  templateUrl: './eye-off-icon.component.html',
  styleUrl: './eye-off-icon.component.css',
})
export class EyeOffIconComponent {
  @Input() size = 18;
  @Input() color = '';
}
