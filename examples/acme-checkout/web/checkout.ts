import { formatTotal } from './pricing';

export class CheckoutPage {
  render(total: number) {
    return formatTotal(total);
  }
}
