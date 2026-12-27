import { useState } from 'react';
import { Segmented, Empty, ErrorBox, Loading, Screen } from '../ui';
import { useFetch } from '../hooks';
import { OrderRow } from './Home';

const FILTERS = [{ value: '', label: 'All' }, { value: 'pending', label: 'To pay' }, { value: 'ready', label: 'Ready' }, { value: 'collected', label: 'Done' }];

export default function Orders({ navigation }) {
  const [status, setStatus] = useState('');
  const { data, loading, error, reload, refresh, refreshing } = useFetch('/orders/', { status });
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      <Segmented value={status} onChange={setStatus} options={FILTERS} />
      {loading && !data ? <Loading /> : error && !data ? <ErrorBox error={error} retry={reload} /> : data.results.length === 0 ? <Empty title="No orders here" /> :
        data.results.map((o) => <OrderRow key={o.id} o={o} onPress={() => navigation.navigate('OrderDetail', { id: o.id })} />)}
    </Screen>
  );
}
