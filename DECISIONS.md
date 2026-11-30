# DECISIONS

## 01 The visit

**Primary dispatch: S04 – Foothills Community Garden**

I would prioritise S04 because its temperature readings show a continuous increase in warm bias, especially during sunny periods. The estimated bias increases from around 0.2°C to 5.7°C towards the end of the data. This works out to approximately 0.16°C per day. Around 62% of the temperature readings from this station have been excluded from the spring summary.

A simple fixed correction will not solve this problem because the temperature difference keeps increasing over time.

There is also a problem with the rain gauge. The readings suggest that the funnel was blocked and later released a large amount of accumulated water. The maintenance note from 2 April also mentions leaves and a bird nest inside the funnel. This supports the possibility of a blockage, but it does not confirm the exact cause.

### 60-minute inspection plan

1. **First 10 minutes – Check the temperature shield and mounting.**  
   Check whether the shield is clean and properly ventilated. Also inspect the recently painted post to see whether it could be affecting airflow or reflecting heat towards the sensor.

2. **10–25 minutes – Compare temperature readings.**  
   Use a calibrated thermometer beside the station sensor in a shaded and ventilated position. Compare the readings and record the time and weather conditions. Do not make any changes based on just one reading.

3. **25–40 minutes – Inspect the rain gauge.**  
   Remove any leaves or other material blocking the funnel. Check the tipping mechanism and perform a measured water test to see whether the recorded output matches the expected result.

4. **40–50 minutes – Check the installation and logger.**  
   Take photographs of the setup, check the sensor position, inspect the cables and connections, and make sure the logger clock and settings are correct.

5. **50–60 minutes – Record the findings.**  
   Note the inspection results, thermometer readings, rain gauge test results and any changes made. Keep the original data and record the time of any maintenance work.

**Second priority: S03 – Valley Library**

S03 would be my next priority. Its temperature data contains several sudden spikes and a long period where the readings remain exactly the same. This flat period contains 481 samples and lasts around 80 hours, which suggests a possible problem with the temperature channel.

However, the issue is in historical data and the affected readings can be identified separately. S04 is a more urgent visit because its temperature bias is still increasing and could continue affecting future data.

The other stations also have issues. S02 has a pressure change, S06 has a clock offset and S07 has a wind measurement scale issue. These problems have corrections supported by the current analysis, although they should still be checked. Overall, I would visit S04 first because it has the greatest ongoing impact.

This recommendation is based on the data and does not automatically mean that the physical equipment is faulty.

## 02 My least certain decision

**S04 temperature drift starting date**

The most uncertain decision was deciding when the temperature drift at S04 actually started.

The data shows that the temperature readings became increasingly higher, especially during sunny periods. An earlier trend estimate suggests that the problem may have started around 7 March. However, the difference during the initial days was quite small and could also be part of normal daily variation.

Because of this, removing all the readings from 7 March could mean losing some valid data. The maintenance note about painting the post on 15 March is useful information, but it does not confirm that the painting caused the problem or that the drift started on that date.

To be more certain, I would need the actual date of the painting work, photographs of the station before and after maintenance, or readings from a reliable reference thermometer.

For now, I decided to keep the earlier readings and exclude the temperature data from 17 March onwards. I have also kept the exact starting date uncertain rather than claiming that the problem definitely began on a particular day.

## 03 Where the AI was wrong

While analysing S04, the AI suggested that the temperature drift might have started around 7 March based on the trend in the readings.

**What went wrong:** The suggested date was treated as more certain than it really was. The temperature difference during the first few days was quite small, so we could not confidently say that the sensor problem started on 7 March.

**Why it seemed reasonable:** The readings showed a gradual increase in temperature bias, which made it possible that the problem had started earlier than the period where the issue became more noticeable.

**How we checked it:** We went back to the actual readings and looked at how the temperature difference changed over time. We also considered the maintenance note about the post being painted on 15 March, but did not treat it as proof of when the problem started.

**Our final decision:** We kept the earlier readings and excluded S04 temperature data from 17 March onwards. We also mentioned that the exact starting date could not be confirmed.

**What we learned:** We should not accept an AI suggestion without checking the actual data. Even if an answer looks correct, it may not be completely accurate. It is important to verify the results and clearly mention when something is uncertain.

## 04 Scaling to 500 stations

If this system is expanded to 500 stations, I would make a few changes to how the data is compared and how problems are prioritised.

**What I would change**

Instead of comparing every station with all the others, I would compare stations that are geographically close and have similar elevations. This would make the comparison more meaningful because weather conditions can differ between locations.

I would also rank problems based on how much data is affected, whether the problem is still continuing, how confident we are about the finding and whether there is a reliable correction available.

**What I would avoid**

I would not treat maintenance notes as proof that a sensor has failed. They should only be used as additional information. I would also avoid removing every unusual reading because some extreme values may be genuine weather events.

**What I would not automate**

I would not allow the system to automatically send technicians, change important station details such as location or elevation, or decide an exact starting date for a gradual sensor problem when the data is not clear.

Automatic corrections should only be used when there is strong evidence, such as a confirmed clock offset, an incorrect GPS position, duplicate records or a clearly identified unit conversion issue.

If the system is unsure, it should flag the issue for someone to review instead of making changes automatically.

## 05 Solar noon calculation at S04 on 20 March 2025

The longitude of S04 is approximately 105.146° West.

The Earth rotates by 15 degrees in one hour, which means every degree of longitude represents about four minutes of solar time.

First, I calculated the time difference:

105.146 × 4 = 420.584 minutes

This is approximately 7 hours and 35 seconds.

Since the station is west of the Prime Meridian, solar noon occurs later than 12:00 UTC.

12:00 UTC + 7 hours and 35 seconds gives approximately 19:00:35 UTC.

After applying the equation of time correction for 20 March, which is approximately 7 to 8 minutes, the estimated apparent solar noon is around 19:08 UTC.

This is approximately 12:08 in local daylight time, assuming a UTC−6 time zone.

This calculation is an estimate and may differ slightly from the actual solar noon. It can be used to check whether the daily maximum in GHI is occurring at a reasonable time. However, clouds, weather conditions and the 10-minute recording interval can affect when the highest reading is recorded.
