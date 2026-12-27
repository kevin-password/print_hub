import { Link } from 'react-router-dom';
import { PageHead } from '../components/ui';
import { useTitle } from '../lib/hooks';

export default function Privacy() {
  useTitle('Privacy policy');
  return (
    <div className="wrap-narrow page stack-lg">
      <PageHead title="Privacy policy" sub="What PrintHub keeps about you and why." />
      <section className="stack"><h2>What we collect</h2>
        <ul>
          <li>Your account: username, email, phone number and name.</li>
          <li>Your orders: the files you upload to print, the print options, the price and the collection station.</li>
          <li>Your payments: the mobile-money transaction ID, phone number and confirmation message you give us, and your wallet balance.</li>
          <li>Notifications: your push token, so we can tell your phone about order updates, and your WhatsApp opt-in if you switch it on.</li>
          <li>Problems: if the website or app crashes, a short report (what failed, which screen, device type) is sent to us so we can fix it.</li>
        </ul></section>
      <section className="stack"><h2>Why</h2><p>To print your documents, take payment, tell you when your order is ready, and keep honest accounts. We do not sell your data and we do not show advertising.</p></section>
      <section className="stack"><h2>Who sees it</h2><p>PrintHub administrators and the agent at the station that prints your order can see your orders and the contact details needed to serve you. Order updates are sent to you by email, push notification and, only if you opt in, WhatsApp.</p></section>
      <section className="stack"><h2>Children</h2><p>PrintHub Cares shows photos of children only with the permission of the school and parents. Gifts to the fund are listed with a name you choose, or as Anonymous.</p></section>
      <section className="stack"><h2>Deleting your account</h2>
        <p>Open the app, go to More, then My profile, then Delete my account. You can also email or message us from the contact details on the PrintHub site and we will do it for you. Deleting removes your sign-in and your personal details. Past orders and payments stay as anonymous records because we need them for our accounts.</p></section>
      <p className="muted small">Questions? Use the contact details on the <Link to="/">PrintHub home page</Link>.</p>
    </div>
  );
}
