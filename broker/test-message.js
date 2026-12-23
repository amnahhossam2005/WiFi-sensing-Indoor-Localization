// Pretends to be the ESP32 and sends a short walk and fall. Start the broker
// first, then run: npm run test-message
import { readFile } from 'node:fs/promises'
import mqtt from 'mqtt'

const { topic } = JSON.parse(await readFile(new URL('../public/mqtt.json', import.meta.url)))
const events = [
  { id: 'test', event: 'enter', x: 0.5, y: 2.0 },
  { id: 'test', event: 'walking', x: 2.0, y: 1.5 },
  { id: 'test', event: 'sitting', x: 3.5, y: 1.2 },
  { id: 'test', event: 'walking', x: 2.5, y: 2.5 },
  { id: 'test', event: 'falling', x: 2.5, y: 2.5 },
  { id: 'test', event: 'leave', x: 0.5, y: 2.0 },
]

let client
try {
  client = await mqtt.connectAsync('mqtt://127.0.0.1:1883', { clientId: 'pc-test', reconnectPeriod: 0 }, false)
} catch {
  console.error('No broker found. Run "npm run broker" in another terminal first.')
  process.exit(1)
}
for (const event of events) {
  const message = JSON.stringify(event)
  await client.publishAsync(topic, message)
  console.log('sent', message)
  await new Promise((resolve) => setTimeout(resolve, 2000))
}
await client.endAsync()
