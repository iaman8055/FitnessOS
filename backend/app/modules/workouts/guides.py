# ruff: noqa: E501, RUF001  (prose content: long sentences and typographic dashes are intended)
"""How-to steps for the global exercise library (shown to members as the exercise tutorial).

Keyed by the exact names in ``library.GLOBAL_EXERCISES``; migration 0017 writes them into
``exercises.instructions`` for global rows that don't have steps yet. General form cues only:
not medical advice, and a trainer's notes on the plan take precedence.
"""

GUIDES: dict[str, list[str]] = {
    # Chest
    "Barbell Bench Press": [
        "Lie on the bench with eyes under the bar, feet flat and shoulder blades squeezed together.",
        "Grip slightly wider than shoulder width and unrack the bar over your shoulders.",
        "Lower the bar under control to your mid-chest, elbows about 45° from your body.",
        "Press back up in a slight arc until your arms are straight. Keep your hips on the bench.",
    ],
    "Incline Dumbbell Press": [
        "Set the bench to 30–45° and sit back with a dumbbell on each thigh.",
        "Kick the weights up and hold them over your upper chest, palms facing forward.",
        "Lower slowly until the dumbbells are beside your upper chest, elbows slightly tucked.",
        "Press up and slightly in until your arms are straight, without banging the weights.",
    ],
    "Dumbbell Bench Press": [
        "Lie flat with a dumbbell in each hand over your chest, feet planted.",
        "Pull your shoulder blades back and down to keep your chest up.",
        "Lower the dumbbells to the sides of your chest with elbows about 45° out.",
        "Press back up until your arms are straight, keeping the weights under control.",
    ],
    "Push-up": [
        "Start in a high plank, hands just wider than shoulders, body in a straight line.",
        "Brace your core and squeeze your glutes so your hips don't sag.",
        "Lower your chest toward the floor with elbows about 45° from your body.",
        "Push the floor away until your arms are straight. Drop to your knees to make it easier.",
    ],
    "Cable Fly": [
        "Set both pulleys at chest height, take a handle in each hand and step forward.",
        "Keep a soft bend in your elbows and a slight forward lean.",
        "Bring your hands together in a wide hugging arc in front of your chest.",
        "Return slowly until you feel a stretch across your chest, keeping the elbow bend fixed.",
    ],
    "Machine Chest Press": [
        "Adjust the seat so the handles line up with your mid-chest.",
        "Sit tall with your back against the pad and grip the handles.",
        "Press forward until your arms are nearly straight, without locking your elbows hard.",
        "Return slowly until you feel a stretch in your chest.",
    ],
    "Chest Dip": [
        "Grip the bars and lift yourself up with straight arms.",
        "Lean your torso forward slightly and bend your knees.",
        "Lower yourself until your shoulders are just below your elbows, or as far as is comfortable.",
        "Press back up to straight arms. Use an assisted machine or band if needed.",
    ],
    # Back
    "Deadlift": [
        "Stand with mid-foot under the bar, feet hip-width apart.",
        "Hinge down and grip just outside your legs; shins touch the bar, back flat, chest up.",
        "Brace your core and push the floor away, keeping the bar close to your legs.",
        "Stand tall with hips and knees locked out, then lower the bar the same way under control.",
    ],
    "Pull-up": [
        "Hang from the bar with hands slightly wider than shoulders, palms facing away.",
        "Pull your shoulder blades down and back before you bend your arms.",
        "Pull until your chin clears the bar, leading with your chest.",
        "Lower all the way to straight arms under control. Use a band or machine for help.",
    ],
    "Lat Pulldown": [
        "Sit with your thighs under the pads and grip the bar slightly wider than shoulders.",
        "Lean back a little and keep your chest up.",
        "Pull the bar to your upper chest by driving your elbows down toward your hips.",
        "Let the bar rise slowly until your arms are straight and your lats are stretched.",
    ],
    "Barbell Row": [
        "Hold the bar with an overhand grip, hinge at the hips until your torso is about 45°.",
        "Keep your back flat and knees slightly bent.",
        "Pull the bar to your lower ribs, squeezing your shoulder blades together.",
        "Lower under control without letting your back round.",
    ],
    "One-arm Dumbbell Row": [
        "Put one knee and hand on a bench, other foot on the floor, back flat.",
        "Hold the dumbbell with your free arm hanging straight down.",
        "Pull the dumbbell toward your hip, keeping your elbow close to your body.",
        "Lower slowly to a full stretch, then repeat. Switch sides after the set.",
    ],
    "Seated Cable Row": [
        "Sit with feet on the platform, knees slightly bent, and grip the handle.",
        "Sit tall with your chest up and arms straight.",
        "Pull the handle to your stomach, squeezing your shoulder blades together.",
        "Let your arms extend slowly without rounding your back or rocking.",
    ],
    "Chest-supported Row": [
        "Set an incline bench to about 30–45° and lie chest-down with a dumbbell in each hand.",
        "Let your arms hang straight down.",
        "Row the dumbbells up toward your hips, squeezing your shoulder blades.",
        "Lower slowly. Keep your chest on the pad the whole time.",
    ],
    "Face Pull": [
        "Set a rope on a cable at upper-chest to face height.",
        "Grip the rope with thumbs toward you and step back with arms straight.",
        "Pull the rope toward your face, splitting the ends and driving elbows high and back.",
        "Pause, then return slowly with control.",
    ],
    # Shoulders
    "Overhead Press": [
        "Hold the bar at shoulder height, hands just wider than shoulders, elbows slightly forward.",
        "Brace your core and squeeze your glutes. Don't lean back.",
        "Press the bar straight up, moving your head back slightly so the bar passes your face.",
        "Finish with the bar over your mid-foot, then lower under control to your shoulders.",
    ],
    "Seated Dumbbell Shoulder Press": [
        "Sit on an upright bench with your back supported and dumbbells at shoulder height.",
        "Keep your palms facing forward and your core braced.",
        "Press the dumbbells overhead until your arms are straight.",
        "Lower slowly back to shoulder height.",
    ],
    "Lateral Raise": [
        "Stand tall with a dumbbell in each hand at your sides, slight bend in your elbows.",
        "Raise the dumbbells out to the sides, leading with your elbows.",
        "Stop at shoulder height; don't shrug.",
        "Lower slowly. Use a light weight you can control.",
    ],
    "Rear Delt Fly": [
        "Hinge forward at the hips with a flat back, dumbbells hanging under your chest.",
        "Keep a soft bend in your elbows.",
        "Raise the dumbbells out to the sides until your arms line up with your body.",
        "Squeeze the back of your shoulders, then lower slowly.",
    ],
    "Arnold Press": [
        "Sit or stand holding dumbbells in front of your shoulders, palms facing you.",
        "As you press up, rotate your palms to face forward.",
        "Finish with straight arms overhead.",
        "Reverse the rotation on the way down back to the start.",
    ],
    # Arms
    "Barbell Curl": [
        "Stand with the bar at your thighs, hands shoulder-width apart, palms forward.",
        "Keep your elbows pinned to your sides.",
        "Curl the bar up toward your shoulders without swinging your body.",
        "Squeeze at the top, then lower slowly to straight arms.",
    ],
    "Dumbbell Curl": [
        "Stand with a dumbbell in each hand, palms facing forward, elbows at your sides.",
        "Curl the weights up toward your shoulders.",
        "Keep your upper arms still; don't swing.",
        "Lower slowly until your arms are straight.",
    ],
    "Hammer Curl": [
        "Hold dumbbells at your sides with palms facing each other.",
        "Keeping your elbows at your sides, curl the weights up.",
        "Keep your palms facing each other the whole time.",
        "Lower slowly to straight arms.",
    ],
    "Cable Triceps Pushdown": [
        "Attach a bar or rope to a high pulley and grip it with elbows at your sides.",
        "Lean forward slightly and keep your upper arms still.",
        "Push down until your arms are straight, squeezing your triceps.",
        "Let your forearms rise slowly to about 90° at the elbow.",
    ],
    "Overhead Triceps Extension": [
        "Hold one dumbbell with both hands overhead, arms straight.",
        "Keep your elbows pointing forward and close to your head.",
        "Lower the dumbbell behind your head by bending your elbows.",
        "Straighten your arms to lift it back up. Keep your core braced.",
    ],
    "Close-grip Bench Press": [
        "Lie on a bench and grip the bar about shoulder-width apart.",
        "Unrack and hold the bar over your chest.",
        "Lower to your lower chest, keeping your elbows close to your body.",
        "Press back up, focusing on your triceps.",
    ],
    "Skull Crusher": [
        "Lie on a bench holding an EZ bar over your chest with straight arms.",
        "Tilt your arms slightly back toward your head.",
        "Bend only at the elbows to lower the bar toward your forehead.",
        "Straighten your arms to press back up. Keep your elbows from flaring out.",
    ],
    # Legs
    "Back Squat": [
        "Rest the bar on your upper back, not your neck. Feet shoulder-width, toes slightly out.",
        "Brace your core and keep your chest up.",
        "Sit down and back between your hips, knees tracking over your toes.",
        "Go as deep as you can with a flat back, then drive up through your whole foot.",
    ],
    "Front Squat": [
        "Rest the bar on the front of your shoulders, elbows high, fingers lightly under the bar.",
        "Feet shoulder-width, core braced, chest tall.",
        "Squat down keeping your torso upright and elbows up.",
        "Drive up through your whole foot to stand.",
    ],
    "Goblet Squat": [
        "Hold one dumbbell vertically against your chest with both hands.",
        "Stand with feet shoulder-width, toes slightly out.",
        "Squat down between your knees, keeping your chest up and elbows inside your knees.",
        "Push through your heels to stand back up.",
    ],
    "Leg Press": [
        "Sit with your back flat on the pad and feet shoulder-width on the platform.",
        "Release the safety and lower the platform until your knees are about 90°.",
        "Keep your lower back on the pad; don't let it round at the bottom.",
        "Press up without locking your knees hard.",
    ],
    "Bulgarian Split Squat": [
        "Stand a stride in front of a bench and rest the top of your back foot on it.",
        "Hold dumbbells at your sides and keep your torso tall.",
        "Lower until your front thigh is about parallel to the floor.",
        "Push through your front heel to rise. Do all reps, then switch legs.",
    ],
    "Walking Lunge": [
        "Stand tall with dumbbells at your sides.",
        "Step forward and lower until both knees are about 90°.",
        "Keep your front knee over your foot and your torso upright.",
        "Push through your front heel and step straight into the next lunge.",
    ],
    "Leg Extension": [
        "Adjust the seat so your knees line up with the machine's pivot.",
        "Hook your ankles under the pad and hold the handles.",
        "Straighten your legs to lift the pad and squeeze your quads at the top.",
        "Lower slowly.",
    ],
    "Romanian Deadlift": [
        "Hold the bar at your thighs, feet hip-width, knees slightly bent.",
        "Push your hips back and slide the bar down your thighs, back flat.",
        "Stop when you feel a strong hamstring stretch, usually around mid-shin.",
        "Squeeze your glutes to drive your hips forward and stand up.",
    ],
    "Lying Leg Curl": [
        "Lie face-down on the machine with the pad just above your heels.",
        "Hold the handles and keep your hips pressed into the bench.",
        "Curl your heels toward your glutes.",
        "Lower slowly until your legs are almost straight.",
    ],
    "Hip Thrust": [
        "Sit with your upper back against a bench and a padded bar over your hips.",
        "Plant your feet flat, about hip-width apart.",
        "Drive through your heels to lift your hips until your body is flat from shoulders to knees.",
        "Squeeze your glutes at the top, then lower under control.",
    ],
    "Glute Bridge": [
        "Lie on your back with knees bent and feet flat, hip-width apart.",
        "Brace your core and press through your heels.",
        "Lift your hips until your body forms a straight line from shoulders to knees.",
        "Squeeze your glutes, then lower slowly.",
    ],
    "Standing Calf Raise": [
        "Stand on the platform with the balls of your feet on the edge, shoulders under the pads.",
        "Let your heels drop below the platform for a stretch.",
        "Rise up onto your toes as high as you can.",
        "Pause at the top, then lower slowly.",
    ],
    "Seated Calf Raise": [
        "Sit with the pad on your lower thighs and the balls of your feet on the platform.",
        "Release the safety and let your heels drop for a stretch.",
        "Push up onto your toes as high as you can.",
        "Pause, then lower slowly.",
    ],
    "Step-up": [
        "Stand facing a box or bench with dumbbells at your sides.",
        "Place one whole foot on the box.",
        "Drive through that heel to step up until your leg is straight.",
        "Step down slowly with the same leg. Do all reps, then switch.",
    ],
    # Core
    "Plank": [
        "Rest on your forearms with elbows under your shoulders.",
        "Step your feet back so your body is a straight line from head to heels.",
        "Brace your core and squeeze your glutes; don't let your hips sag or pike.",
        "Breathe steadily and hold for the set time.",
    ],
    "Side Plank": [
        "Lie on your side with your elbow under your shoulder and legs stacked.",
        "Lift your hips so your body forms a straight line.",
        "Keep your hips high and your core tight.",
        "Hold for the set time, then switch sides.",
    ],
    "Hanging Knee Raise": [
        "Hang from a pull-up bar with straight arms.",
        "Engage your core to stop swinging.",
        "Lift your knees toward your chest by curling your pelvis up.",
        "Lower slowly without swinging.",
    ],
    "Cable Crunch": [
        "Kneel facing a high pulley holding a rope beside your head.",
        "Keep your hips still.",
        "Crunch down by curling your spine, bringing your elbows toward your thighs.",
        "Return slowly to the start.",
    ],
    "Dead Bug": [
        "Lie on your back with arms pointing up and knees bent at 90° over your hips.",
        "Press your lower back into the floor.",
        "Slowly lower one arm and the opposite leg toward the floor.",
        "Return and switch sides, keeping your lower back down the whole time.",
    ],
    "Russian Twist": [
        "Sit with knees bent and lean back slightly with a straight back.",
        "Lift your feet off the floor if you can; keep them down to make it easier.",
        "Rotate your torso to one side, then the other.",
        "Move with control. Holding a weight makes it harder.",
    ],
    "Ab Wheel Rollout": [
        "Kneel holding the ab wheel under your shoulders.",
        "Brace your core and squeeze your glutes.",
        "Roll forward slowly as far as you can without your lower back sagging.",
        "Pull back to the start using your core.",
    ],
    # Cardio & conditioning
    "Treadmill Walk": [
        "Start slow and build up to a brisk pace where you can still talk.",
        "Stand tall and swing your arms naturally.",
        "Avoid holding the handrails so you work harder and keep good posture.",
        "Add incline to raise the intensity.",
    ],
    "Treadmill Run": [
        "Warm up with a few minutes of walking first.",
        "Run with a tall posture and short, quick steps under your body.",
        "Land on your mid-foot and keep your shoulders relaxed.",
        "Cool down with a few minutes of walking.",
    ],
    "Stationary Bike": [
        "Set the seat so your knee is slightly bent at the bottom of the pedal stroke.",
        "Start with light resistance to warm up.",
        "Keep a steady cadence and add resistance for harder intervals.",
        "Keep your upper body relaxed.",
    ],
    "Rowing Machine": [
        "Strap your feet in and grab the handle with straight arms.",
        "Drive with your legs first, then lean back slightly, then pull the handle to your ribs.",
        "Return in reverse: arms, then body, then legs.",
        "Keep a smooth rhythm; most of the power comes from your legs.",
    ],
    "Elliptical": [
        "Step on and hold the handles.",
        "Push and pull smoothly, keeping your heels down.",
        "Stand tall without leaning on the handles.",
        "Increase resistance or incline to make it harder.",
    ],
    "Stair Climber": [
        "Start at a slow speed.",
        "Step with your whole foot and keep your posture upright.",
        "Hold the rails only lightly for balance.",
        "Increase speed gradually.",
    ],
    "Jump Rope": [
        "Hold the handles at hip height with elbows close to your body.",
        "Turn the rope with your wrists, not your arms.",
        "Jump just high enough to clear the rope and land softly on the balls of your feet.",
        "Start with short rounds and build up.",
    ],
    "Burpee": [
        "From standing, squat down and place your hands on the floor.",
        "Jump or step your feet back into a plank.",
        "Do a push-up if you can, then jump or step your feet back to your hands.",
        "Stand up and jump with your arms overhead.",
    ],
    "Kettlebell Swing": [
        "Stand with feet shoulder-width and the kettlebell slightly in front of you.",
        "Hinge at the hips, grab the bell and hike it back between your legs.",
        "Snap your hips forward to swing the bell to chest height; your arms just guide it.",
        "Let it swing back between your legs and repeat. Keep your back flat.",
    ],
    "Box Jump": [
        "Stand facing a box at a height you can land on safely.",
        "Swing your arms back and bend your knees.",
        "Jump explosively and land softly on the box with your whole foot.",
        "Stand up fully, then step down; don't jump down.",
    ],
    "Mountain Climber": [
        "Start in a high plank with hands under your shoulders.",
        "Drive one knee toward your chest.",
        "Switch legs quickly, as if running in place.",
        "Keep your hips level and core tight.",
    ],
    # Mobility
    "Cat-Cow": [
        "Start on hands and knees, hands under shoulders and knees under hips.",
        "Breathe in as you drop your belly and lift your chest and tailbone (cow).",
        "Breathe out as you round your back toward the ceiling and tuck your chin (cat).",
        "Move slowly with your breath.",
    ],
    "World's Greatest Stretch": [
        "Step into a long lunge and put both hands on the floor inside your front foot.",
        "Drop your back knee if you need to.",
        "Rotate your torso and reach the arm on the front-leg side toward the ceiling.",
        "Return the hand to the floor, then switch sides.",
    ],
    "Hip Flexor Stretch": [
        "Kneel on one knee with the other foot in front, both knees at 90°.",
        "Tuck your pelvis and squeeze the glute of the back leg.",
        "Shift forward gently until you feel a stretch at the front of the back hip.",
        "Hold, breathing slowly, then switch sides.",
    ],
    "Foam Roll Quads": [
        "Lie face-down with the foam roller under the front of your thighs.",
        "Support yourself on your forearms.",
        "Roll slowly from just above your knees to your hips.",
        "Pause on tight spots and breathe. Avoid rolling over the kneecap.",
    ],
    "Band Pull-apart": [
        "Hold a resistance band at shoulder height with straight arms.",
        "Pull the band apart by squeezing your shoulder blades together.",
        "Bring the band to your chest.",
        "Return slowly with control.",
    ],
}
