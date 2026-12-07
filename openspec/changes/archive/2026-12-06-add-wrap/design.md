# Design

The sketch (the one named, else the last one closed) is selected under
mark 4 and the face (a face_id or a point, resolved as the other
part-feature tools do) under mark 1. Those are the only marks that built a
wrap in the probe. `InsertWrapFeature2(type, thickness_m, reverse, 0, 10)`
uses the analytical method and the dialog's default mesh factor.

Emboss and deboss go through `build_feature`: no new feature, or no volume
change, is an error and the feature is deleted. A change the wrong way (an
emboss that lost volume) is deleted too, with a hint to try `reverse`.
A scribe changes no volume, so it is judged by the face count, which must
grow. A scribe is sent 1 mm because SOLIDWORKS does not build one with a
thickness of 0.

Mock: an emboss adds 20 mm^3 per mm and a deboss removes that much; a
scribe adds a face.
