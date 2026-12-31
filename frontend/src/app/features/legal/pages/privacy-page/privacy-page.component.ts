import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { OPERATOR } from '../../operator';

/** プライバシーポリシー。Google の Places API を使うために公開が必要。 */
@Component({
  selector: 'app-privacy-page',
  standalone: true,
  imports: [RouterLink],
  templateUrl: './privacy-page.component.html',
  styleUrl: '../legal-page.css',
})
export class PrivacyPageComponent {
  readonly operator = OPERATOR;
}
