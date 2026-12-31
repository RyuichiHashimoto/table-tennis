import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { OPERATOR } from '../../operator';

/** 利用規約。Google の Places API を使うために公開が必要。 */
@Component({
  selector: 'app-terms-page',
  standalone: true,
  imports: [RouterLink],
  templateUrl: './terms-page.component.html',
  styleUrl: '../legal-page.css',
})
export class TermsPageComponent {
  readonly operator = OPERATOR;
}
