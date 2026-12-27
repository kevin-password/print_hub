import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Animated, KeyboardAvoidingView, Platform, Pressable, RefreshControl, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { C, R, STATUS, shadow } from './theme';

export function Screen({ children, scroll = true, onRefresh, refreshing = false, pad = true, style }) {
  const body = scroll ? (
    <ScrollView contentContainerStyle={[pad && { padding: 16 }, { paddingBottom: 40, gap: 14 }, style]} keyboardShouldPersistTaps="handled"
      refreshControl={onRefresh ? <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={C.blue} /> : undefined}>{children}</ScrollView>
  ) : <View style={[{ flex: 1 }, pad && { padding: 16 }, style]}>{children}</View>;
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.paper }} edges={['left', 'right', 'bottom']}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>{body}</KeyboardAvoidingView>
    </SafeAreaView>
  );
}

export const H1 = ({ children, style }) => <Text style={[s.h1, style]}>{children}</Text>;
export const H2 = ({ children, style }) => <Text style={[s.h2, style]}>{children}</Text>;
export const P = ({ children, muted, small, style, ...rest }) => <Text style={[s.p, muted && { color: C.muted }, small && { fontSize: 13 }, style]} {...rest}>{children}</Text>;
export const Row = ({ children, style }) => <View style={[{ flexDirection: 'row', alignItems: 'center', gap: 10 }, style]}>{children}</View>;
export const Between = ({ children, style }) => <View style={[{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10 }, style]}>{children}</View>;

export function Card({ children, style, onPress, tone }) {
  const Wrap = onPress ? Pressable : View;
  return <Wrap onPress={onPress} style={[s.card, tone === 'warm' && { backgroundColor: C.amber }, style]}>{children}</Wrap>;
}

export function Button({ title, onPress, variant = 'primary', loading, disabled, small, style }) {
  const bg = variant === 'primary' ? C.blue : variant === 'danger' ? C.red : variant === 'orange' ? C.orange : 'transparent';
  const fg = variant === 'ghost' ? C.blue : '#fff';
  const off = disabled || loading;
  return (
    <Pressable onPress={off ? undefined : onPress} style={({ pressed }) => [s.btn, small && { paddingVertical: 9, paddingHorizontal: 14 }, { backgroundColor: bg, opacity: off ? 0.5 : pressed ? 0.85 : 1 },
      variant === 'ghost' && { borderWidth: 1.5, borderColor: C.blue }, style]} accessibilityRole="button">
      {loading ? <ActivityIndicator color={fg} /> : <Text style={[s.btnText, { color: fg }, small && { fontSize: 14 }]}>{title}</Text>}
    </Pressable>
  );
}

export function Field({ label, hint, error, style, ...input }) {
  return (
    <View style={[{ gap: 5 }, style]}>
      {label ? <Text style={s.label}>{label}</Text> : null}
      <TextInput placeholderTextColor="#9aa6bd" style={[s.input, error && { borderColor: C.red }, input.multiline && { minHeight: 80, textAlignVertical: 'top' }]} autoCapitalize="none" {...input} />
      {error ? <Text style={{ color: C.red, fontSize: 13 }}>{error}</Text> : hint ? <Text style={{ color: C.muted, fontSize: 13 }}>{hint}</Text> : null}
    </View>
  );
}

export function Badge({ status, children }) {
  const t = STATUS[status] || { bg: C.blueSoft, fg: C.blue };
  return <View style={{ backgroundColor: t.bg, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 20 }}><Text style={{ color: t.fg, fontWeight: '700', fontSize: 12 }}>{children || status}</Text></View>;
}

export function Segmented({ value, onChange, options }) {
  return (
    <View style={s.seg}>
      {options.map((o) => (
        <Pressable key={String(o.value)} onPress={() => onChange(o.value)} style={[s.segItem, value === o.value && { backgroundColor: C.blue }]}>
          <Text style={{ color: value === o.value ? '#fff' : C.ink2, fontWeight: '600', fontSize: 14 }}>{o.label}</Text>
        </Pressable>))}
    </View>
  );
}

export function Toggle({ label, value, onChange, hint }) {
  return (
    <Pressable onPress={() => onChange(!value)} style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
      <View style={[s.check, value && { backgroundColor: C.blue, borderColor: C.blue }]}>{value ? <Text style={{ color: '#fff', fontWeight: '800' }}>✓</Text> : null}</View>
      <View style={{ flex: 1 }}><Text style={{ color: C.ink, fontSize: 16 }}>{label}</Text>{hint ? <Text style={{ color: C.muted, fontSize: 13 }}>{hint}</Text> : null}</View>
    </Pressable>
  );
}

export function Stepper({ value, onChange, min = 1, max = 1000 }) {
  return (
    <Row>
      <Pressable style={s.step} onPress={() => onChange(Math.max(min, value - 1))}><Text style={s.stepText}>−</Text></Pressable>
      <Text style={{ fontSize: 20, fontWeight: '700', minWidth: 40, textAlign: 'center', color: C.ink }}>{value}</Text>
      <Pressable style={s.step} onPress={() => onChange(Math.min(max, value + 1))}><Text style={s.stepText}>+</Text></Pressable>
    </Row>
  );
}

export const Loading = ({ label }) => <View style={{ padding: 40, alignItems: 'center', gap: 10 }}><ActivityIndicator size="large" color={C.blue} />{label ? <P muted>{label}</P> : null}</View>;

export function ErrorBox({ error, retry }) {
  return (
    <Card tone="warm" style={{ gap: 8 }}>
      <Text style={{ color: C.ink, fontWeight: '700' }}>Something went wrong</Text>
      <P muted>{error?.message || String(error)}</P>
      {retry ? <Button title="Try again" variant="ghost" small onPress={retry} /> : null}
    </Card>
  );
}

export const Empty = ({ title, text, action }) => <Card style={{ alignItems: 'center', gap: 8, padding: 26 }}><Text style={{ fontWeight: '700', fontSize: 17, color: C.ink }}>{title}</Text>{text ? <P muted style={{ textAlign: 'center' }}>{text}</P> : null}{action}</Card>;

export function Stat({ value, label, color = C.ink }) {
  return <View style={[s.card, { flex: 1, padding: 12 }]}><Text style={{ fontSize: 20, fontWeight: '800', color }} numberOfLines={1} adjustsFontSizeToFit>{value}</Text><Text style={{ color: C.muted, fontSize: 12 }}>{label}</Text></View>;
}

export function Wordmark({ size = 28 }) {
  return <Text style={{ fontSize: size, fontWeight: '800' }}><Text style={{ color: C.navy, fontStyle: 'italic' }}>Print</Text><Text style={{ color: C.orange }}>hub</Text></Text>;
}

export function Toast({ message, kind, onDone }) {
  const op = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (!message) return undefined;
    Animated.timing(op, { toValue: 1, duration: 160, useNativeDriver: true }).start();
    const t = setTimeout(() => Animated.timing(op, { toValue: 0, duration: 200, useNativeDriver: true }).start(onDone), 3200);
    return () => clearTimeout(t);
  }, [message]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!message) return null;
  return (
    <Animated.View pointerEvents="none" style={[s.toast, { opacity: op, backgroundColor: kind === 'error' ? C.red : C.ink }]}>
      <Text style={{ color: '#fff', fontSize: 15 }}>{message}</Text>
    </Animated.View>
  );
}

export function TimelineView({ timeline }) {
  if (!timeline) return null;
  return (
    <View style={{ gap: 0 }}>
      {timeline.steps.map((st, i) => {
        const done = st.state === 'completed' || st.state === 'current';
        const bad = st.state === 'cancelled';
        return (
          <View key={st.key} style={{ flexDirection: 'row', gap: 12 }}>
            <View style={{ alignItems: 'center', width: 18 }}>
              <View style={{ width: 16, height: 16, borderRadius: 8, backgroundColor: bad ? C.red : done ? (st.state === 'current' ? C.orange : C.green) : C.rule }} />
              {i < timeline.steps.length - 1 ? <View style={{ width: 2, flex: 1, minHeight: 22, backgroundColor: done && st.state !== 'current' ? C.green : C.rule }} /> : null}
            </View>
            <View style={{ flex: 1, paddingBottom: 12 }}>
              <Text style={{ color: done ? C.ink : C.muted, fontWeight: st.state === 'current' ? '800' : '500', fontSize: 15 }}>{st.label}</Text>
              {st.timestamp ? <Text style={{ color: C.muted, fontSize: 12 }}>{new Date(st.timestamp).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</Text> : null}
            </View>
          </View>);
      })}
    </View>
  );
}

const s = StyleSheet.create({
  h1: { fontSize: 26, fontWeight: '800', color: C.ink },
  h2: { fontSize: 18, fontWeight: '800', color: C.ink },
  p: { fontSize: 15, color: C.ink2, lineHeight: 21 },
  card: { backgroundColor: C.sheet, borderRadius: R, padding: 16, gap: 8, ...shadow },
  btn: { paddingVertical: 14, paddingHorizontal: 20, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  btnText: { fontSize: 16, fontWeight: '700' },
  label: { fontSize: 14, fontWeight: '600', color: C.ink },
  input: { backgroundColor: '#fff', borderWidth: 1.5, borderColor: C.rule, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12, fontSize: 16, color: C.ink },
  seg: { flexDirection: 'row', backgroundColor: '#e9eef8', borderRadius: 12, padding: 3, gap: 3 },
  segItem: { flex: 1, paddingVertical: 9, borderRadius: 10, alignItems: 'center' },
  check: { width: 24, height: 24, borderRadius: 7, borderWidth: 2, borderColor: C.rule, alignItems: 'center', justifyContent: 'center', backgroundColor: '#fff' },
  step: { width: 40, height: 40, borderRadius: 20, backgroundColor: C.blueSoft, alignItems: 'center', justifyContent: 'center' },
  stepText: { fontSize: 22, color: C.blue, fontWeight: '700' },
  toast: { position: 'absolute', bottom: 90, left: 16, right: 16, padding: 14, borderRadius: 12, zIndex: 99 },
});
